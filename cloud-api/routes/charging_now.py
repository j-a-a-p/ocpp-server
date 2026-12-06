"""Whether the signed-in resident is charging, and the price per kWh that applies right now."""
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from crud import energy_price_at, energy_price_versions, get_active_tariff_prices, pricing_strategy_schedule, strategy_on
from day_ahead import quarter_hour_start
from dependencies import get_authenticated_active_resident, get_db_dependency
from models import Card, ChargeTransaction, DayAheadPrice, PowerLog, Resident
from pricing import all_in_price_eur_kwh
from schemas import ChargingNowResponse
from tariff import DAL, NORMAAL, tariff_at, to_local

router = APIRouter(tags=["charging-now"])

# A session counts as going on while a measurement arrived within this long. The chargers report every minute or so.
CHARGING_WINDOW = timedelta(minutes=2)
DAY_AHEAD = "day_ahead_15min"


def is_charging(db: Session, resident: Resident, now: datetime | None = None) -> bool:
    """The resident is charging when one of their cards has a session that started, or reported a measurement,
    within the last two minutes."""
    now = now or datetime.utcnow()
    rfids = [card.rfid for card in db.query(Card.rfid).filter(Card.resident_id == resident.id)]
    if not rfids:
        return False
    since = now - CHARGING_WINDOW
    recent_measurement = (
        db.query(PowerLog.id)
        .join(ChargeTransaction)
        .filter(ChargeTransaction.rfid.in_(rfids), PowerLog.created >= since)
        .first()
    )
    if recent_measurement:
        return True
    recent_start = (
        db.query(ChargeTransaction.id)
        .filter(ChargeTransaction.rfid.in_(rfids), ChargeTransaction.created >= since)
        .first()
    )
    return recent_start is not None


def rate_now(db: Session, now: datetime | None = None) -> tuple[str, float | None, str | None]:
    """The price per kWh of the strategy in force today (Dutch date): the normaal or dal tariff, or the day-ahead price
    of the current 15 minute period. The rate is None when that period has no stored market price yet."""
    now = now or datetime.utcnow()
    versions = energy_price_versions(db)
    if strategy_on(pricing_strategy_schedule(db), to_local(now).date()) == DAY_AHEAD:
        start = quarter_hour_start(now)
        period = db.query(DayAheadPrice).filter(DayAheadPrice.starts_at == start).first()
        if period is None:
            return DAY_AHEAD, None, None
        version = energy_price_at(versions, start)
        return DAY_AHEAD, all_in_price_eur_kwh(
            period.price_eur_mwh, version.markup_eur_kwh, version.energy_tax_eur_kwh, version.vat_percent
        ), None

    active = get_active_tariff_prices(db)
    normaal = active.get(NORMAAL)
    if normaal is None:
        return "normaal_dal", None, None
    dal = active.get(DAL, normaal)
    tariff = tariff_at(now)
    price = normaal if tariff == NORMAAL else dal
    return "normaal_dal", price.total_price_eur_kwh, tariff


@router.get("/charging-now", response_model=ChargingNowResponse)
def read_charging_now(
    db: Session = Depends(get_db_dependency),
    resident: Resident = Depends(get_authenticated_active_resident),
):
    """Whether this resident is charging, and the charge rate now. Requires cookie-based authentication."""
    price_type, rate, tariff = rate_now(db)
    return ChargingNowResponse(charging=is_charging(db, resident), price_type=price_type, rate_eur_kwh=rate, tariff=tariff)
