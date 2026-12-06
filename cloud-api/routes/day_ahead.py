"""The energy price settings, the day-ahead market prices per 15 minutes and the charging plan made from them. Manager only."""
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from crud import energy_price_at, energy_price_versions, pricing_strategy_enabled
from day_ahead import quarter_hour_start
from dependencies import get_db_dependency, require_manager
from models import DayAheadPrice, EnergyPriceVersion, Resident, StationMaxPower
from price_optimizer import PricedPeriod, plan_charging
from pricing import EUR_PER_MWH_TO_EUR_PER_KWH, all_in_price_eur_kwh, total_price_eur_kwh, vat_eur_kwh
from schemas import DayAheadPeriodResponse, DayAheadPricesResponse, EnergyPriceResponse, EnergyPriceUpdate
from tariff import LOCAL_TIMEZONE, to_local

router = APIRouter(tags=["energy-price"])

PERIOD = timedelta(minutes=15)
WINDOW = timedelta(hours=24)
DAY_AHEAD = "day_ahead_15min"


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def max_power_kw(db: Session) -> float | None:
    """The lowest maximum power of the stations that reported one. None when no station has reported."""
    return db.query(func.min(StationMaxPower.max_power_kw)).scalar()


def latest_period_end(db: Session) -> datetime | None:
    """The end of the last stored period: until then the prices are known."""
    latest = db.query(func.max(DayAheadPrice.starts_at)).scalar()
    return latest + PERIOD if latest else None


def next_deadline_utc(now: datetime, deadline_time: str) -> datetime:
    """The next time of day of the deadline in local time (today if it is still ahead, else tomorrow), in UTC."""
    local_now = to_local(now)
    clock = datetime.strptime(deadline_time, "%H:%M").time()
    deadline = datetime.combine(local_now.date(), clock, tzinfo=LOCAL_TIMEZONE)
    if deadline <= local_now:
        deadline = datetime.combine(local_now.date() + timedelta(days=1), clock, tzinfo=LOCAL_TIMEZONE)
    return deadline.astimezone(timezone.utc).replace(tzinfo=None)


def energy_price_response(version: EnergyPriceVersion, max_power: float | None) -> EnergyPriceResponse:
    return EnergyPriceResponse(
        price_type=version.price_type,
        energy_target_kwh=version.energy_target_kwh,
        deadline_time=version.deadline_time,
        markup_eur_kwh=version.markup_eur_kwh,
        energy_tax_eur_kwh=version.energy_tax_eur_kwh,
        vat_percent=version.vat_percent,
        updated_at=version.valid_from,
        max_power_kw=max_power,
    )


def period_response(row: DayAheadPrice, version: EnergyPriceVersion, planned=None) -> DayAheadPeriodResponse:
    """One period with its price split: the market price plus the markup is the net price, then the energy tax and
    the VAT over both. Calculated from the stored market price and the settings that applied when the period started."""
    net = row.price_eur_mwh * EUR_PER_MWH_TO_EUR_PER_KWH + version.markup_eur_kwh
    total = total_price_eur_kwh(net, version.energy_tax_eur_kwh, version.vat_percent)
    return DayAheadPeriodResponse(
        starts_at=row.starts_at,
        market_price_eur_mwh=row.price_eur_mwh,
        net_price_eur_kwh=net,
        energy_tax_eur_kwh=version.energy_tax_eur_kwh,
        vat_percent=version.vat_percent,
        vat_eur_kwh=vat_eur_kwh(total, version.vat_percent),
        total_price_eur_kwh=total,
        planned_power_kw=planned.power_kw if planned else None,
        planned_energy_kwh=planned.energy_kwh if planned else None,
    )


def save_energy_price(db: Session, values: dict) -> EnergyPriceVersion:
    """Saves the settings as the version that applies from the start of the current 15 minute period.

    Nothing is added when the settings are the same as the current version. Saving again within the same period
    replaces that period's version, since no period has been priced with it yet."""
    versions = energy_price_versions(db)
    current = versions[0]
    start = quarter_hour_start(utc_now())
    if current.valid_from == start:
        for field, value in values.items():
            setattr(current, field, value)
        db.commit()
        db.refresh(current)
        return current
    if all(getattr(current, field) == value for field, value in values.items()):
        return current
    version = EnergyPriceVersion(valid_from=start, **values)
    db.add(version)
    db.commit()
    db.refresh(version)
    return version


@router.get("/energy-price", response_model=EnergyPriceResponse)
def read_energy_price(db: Session = Depends(get_db_dependency), _: Resident = Depends(require_manager)):
    """The energy price settings in force now, with the maximum power of the stations."""
    return energy_price_response(energy_price_versions(db)[0], max_power_kw(db))


@router.put("/energy-price", response_model=EnergyPriceResponse)
def update_energy_price(
    update: EnergyPriceUpdate,
    db: Session = Depends(get_db_dependency),
    _: Resident = Depends(require_manager),
):
    """Saves new energy price settings. They apply from the current 15 minute period on; earlier periods keep the
    settings they had. The maximum power is not set here: the stations report it.

    The stored day-ahead market prices are not changed: the markup, energy tax and VAT are added when a price is read."""
    if not pricing_strategy_enabled(db, update.price_type):
        raise HTTPException(status_code=409, detail="This pricing strategy is switched off by management.")
    version = save_energy_price(db, update.model_dump())
    return energy_price_response(version, max_power_kw(db))


@router.get("/day-ahead-prices/next-24h", response_model=DayAheadPricesResponse)
def read_next_24_hours(db: Session = Depends(get_db_dependency), _: Resident = Depends(require_manager)):
    """The next 24 hours in periods of 15 minutes, from the current period on: the market price and the price
    split into net price, energy tax, VAT and total.

    With the day ahead 15 min price type, each period also gets the power that the plan gives it. The plan fills
    the cheapest periods up to the deadline first, each period at its own power."""
    versions = energy_price_versions(db)
    settings = versions[0]
    now = utc_now()
    window_start = quarter_hour_start(now)
    window_end = window_start + WINDOW
    rows = (
        db.query(DayAheadPrice)
        .filter(DayAheadPrice.starts_at >= window_start, DayAheadPrice.starts_at < window_end)
        .order_by(DayAheadPrice.starts_at)
        .all()
    )
    available_until = latest_period_end(db)

    deadline = None
    max_kw = None
    planned_kwh = None
    feasible = None
    planned_by_start = {}
    if settings.price_type == DAY_AHEAD:
        deadline = next_deadline_utc(now, settings.deadline_time)
        max_kw = max_power_kw(db)
        if max_kw is not None:
            horizon = []
            for row in rows:
                if row.starts_at >= deadline:
                    continue
                version = energy_price_at(versions, row.starts_at)
                horizon.append(PricedPeriod(
                    row.starts_at,
                    all_in_price_eur_kwh(row.price_eur_mwh, version.markup_eur_kwh, version.energy_tax_eur_kwh, version.vat_percent),
                ))
            plan = plan_charging(horizon, settings.energy_target_kwh, max_kw)
            planned_by_start = {period.starts_at: period for period in plan.periods}
            planned_kwh = plan.planned_kwh
            # Until the prices reach the deadline, the plan is partial: whether it is feasible is not known yet.
            if available_until is not None and available_until >= deadline:
                feasible = plan.feasible

    periods = [
        period_response(row, energy_price_at(versions, row.starts_at), planned_by_start.get(row.starts_at))
        for row in rows
    ]

    return DayAheadPricesResponse(
        price_type=settings.price_type,
        window_start=window_start,
        window_end=window_end,
        deadline=deadline,
        prices_until=available_until,
        target_kwh=settings.energy_target_kwh,
        planned_kwh=planned_kwh,
        feasible=feasible,
        max_power_kw=max_kw,
        periods=periods,
    )
