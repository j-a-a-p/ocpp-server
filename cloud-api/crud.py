from sqlalchemy.orm import Session, selectinload
from sqlalchemy import and_, or_
from models import (
    Household, Location, Resident, ResidentStatus, Role, Card, RefusedCard,
    ChargingProfile, ProfileType, ProfileStatus, EnergyPriceVersion, Price, TARIFF_TYPES,
    PRICING_STRATEGIES, PricingStrategy, PricingStrategySchedule, DayAheadPrice, NORMAAL_DAL, DAY_AHEAD_15MIN,
)
from pricing import DEFAULT_VAT_PERCENT, all_in_price_eur_kwh
from schemas import CardBase, ChargingProfileCreate, ChargingProfileUpdate
from tariff import DAL, NORMAAL, local_today, tariff_at, to_local
from datetime import datetime, date, timezone
from typing import List, Optional


def _resident_query(db: Session):
    return db.query(Resident).options(
        selectinload(Resident.household).selectinload(Household.members),
        selectinload(Resident.household).selectinload(Household.location),
    )


def get_residents(db: Session, skip: int = 0, limit: int = 100):
    return _resident_query(db).offset(skip).limit(limit).all()

def get_resident(db: Session, resident_id: int):
    return _resident_query(db).filter(Resident.id == resident_id).first()

def get_resident_by_email(db: Session, email: str):
    return _resident_query(db).filter(Resident.email == email).first()

def get_household(db: Session, household_id: int) -> Optional[Household]:
    return (
        db.query(Household)
        .options(selectinload(Household.members))
        .filter(Household.id == household_id)
        .first()
    )

def create_invited_resident(
    db: Session,
    full_name: str,
    email: str,
    roles,
    invite_token: str,
    expires_at: datetime,
    location_id: Optional[int] = None,
    household_id: Optional[int] = None,
    is_main_member: bool = False,
    start_date: Optional[date] = None,
):
    if household_id is None and location_id is not None:
        household = Household(location_id=location_id, start_date=start_date, end_date=None)
        db.add(household)
        db.flush()
        household_id = household.id
        is_main_member = True

    db_resident = Resident(
        full_name=full_name,
        email=email,
        status=ResidentStatus.INVITED,
        invite_token=invite_token,
        invite_expires_at=expires_at,
        household_id=household_id,
        is_main_member=is_main_member,
    )
    db_resident.set_roles(roles)
    db.add(db_resident)
    db.commit()
    return get_resident(db, db_resident.id)


def get_location(db: Session, location_id: int) -> Optional[Location]:
    return db.query(Location).filter(Location.id == location_id).first()


def get_locations(db: Session) -> list[Location]:
    """All locations, by street, house number and description. Locations that are only a description come last."""
    return sorted(db.query(Location).options(selectinload(Location.households)).all(), key=lambda location: location.sort_key)


def find_location(db: Session, fields, exclude_location_id: Optional[int] = None) -> Optional[Location]:
    """The other location with the same street, number, suffix and description (ignoring case), if there is one."""
    identity = Location.identity_of(fields.street_name, fields.house_number, fields.house_number_suffix, fields.description)
    query = db.query(Location)
    if exclude_location_id is not None:
        query = query.filter(Location.id != exclude_location_id)
    return next((location for location in query.all() if location.identity == identity), None)


def households_at_location(db: Session, location_id: int, exclude_household_id: Optional[int] = None) -> list[Household]:
    """All households living (or having lived) at the location."""
    query = db.query(Household).filter(Household.location_id == location_id)
    if exclude_household_id is not None:
        query = query.filter(Household.id != exclude_household_id)
    return query.all()


def check_household_date_conflict(
    db: Session,
    location_id: int,
    start_date: Optional[date],
    end_date: Optional[date],
    exclude_household_id: Optional[int] = None,
) -> Optional[str]:
    """Return a human-readable conflict message if [start_date, end_date] overlaps another household at the location."""
    if start_date is not None and end_date is not None and end_date < start_date:
        return "End date cannot be before start date"

    for other in households_at_location(db, location_id, exclude_household_id=exclude_household_id):
        s1, e1 = other.start_date, other.end_date
        s2, e2 = start_date, end_date
        overlaps = (e1 is None or s2 is None or s2 <= e1) and (e2 is None or s1 is None or s1 <= e2)
        if not overlaps:
            continue
        if e1 is None and e2 is None:
            return "This location already has an active resident. Terminate the current residency first."
        if e1 is not None and s2 is not None and s2 <= e1 and (e2 is None or s1 is None or s1 <= e2):
            return f"Start date must be after the previous residency's end date ({e1.isoformat()})."
        if e2 is None and s1 is not None:
            return f"Cannot clear end date because another residency starts on {s1.isoformat()} at this location."
        if e2 is not None and s1 is not None and e2 >= s1:
            return f"End date must be before the next residency's start date ({s1.isoformat()})."
        return "Residency dates overlap with another household at this location."
    return None


def count_other_active_managers(db: Session, resident_id: int) -> int:
    return (
        db.query(Resident)
        .filter(Resident.id != resident_id, Resident.status == ResidentStatus.ACTIVE, Resident.has_role_sql(Role.MANAGER))
        .count()
    )


def get_household_members(db: Session, resident: Resident):
    """The household members of a main member (everybody else in their household)."""
    if not resident.household_id or not resident.is_main_member:
        return []
    return (
        _resident_query(db)
        .filter(Resident.household_id == resident.household_id, Resident.id != resident.id)
        .order_by(Resident.full_name)
        .all()
    )

def update_resident(db: Session, resident_id: int, updates: dict):
    resident = db.query(Resident).filter(Resident.id == resident_id).first()
    if not resident:
        return None
        
    for key, value in updates.items():
        setattr(resident, key, value)
    
    db.commit()
    return get_resident(db, resident_id)

def get_cards(db: Session, skip: int = 0, limit: int = 100):
    return db.query(Card).offset(skip).limit(limit).all()

def create_card(db: Session, card: CardBase):
    db_card = Card(rfid=card.rfid, name=card.name, resident_id=card.resident_id)
    db.add(db_card)
    db.commit()
    db.refresh(db_card)
    return db_card

def log_refused_card(db: Session, rfid: str, station_id: str):
    refused_card = RefusedCard(rfid=rfid, station_id=station_id)
    db.add(refused_card)
    db.commit()

def update_card_name(db: Session, rfid: str, name: str):
    card = db.query(Card).filter(Card.rfid == rfid).first()
    if not card:
        return None
    
    card.name = name
    db.commit()
    db.refresh(card)
    return card

def get_tariff_prices(db: Session, skip: int = 0, limit: int = 100) -> List[Price]:
    """The normaal and dal prices, newest first. The day-ahead prices of the 15 minute periods are not tariffs."""
    return (
        db.query(Price)
        .filter(Price.price_type.in_(TARIFF_TYPES))
        .order_by(Price.created.desc(), Price.id.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )

def get_active_tariff_prices(db: Session) -> dict[str, Price]:
    """The normaal and dal price that are in force now, by price type. A type without a price is left out."""
    active = {}
    for price_type in TARIFF_TYPES:
        price = Price.get_active_tariff(db, price_type)
        if price is not None:
            active[price_type] = price
    return active

def create_tariff_prices(
    db: Session,
    normaal_total: float,
    start_date: date,
    dal_total: Optional[float] = None,
    energy_tax_eur_kwh: float = 0.0,
    vat_percent: float = DEFAULT_VAT_PERCENT,
) -> List[Price]:
    """Creates a new normaal and dal price and ends the current ones the day before start_date.

    The totals include energy tax and VAT. Without a dal price, dal costs the same as normaal."""
    end_date_for_current = start_date - date.resolution
    for price_type in TARIFF_TYPES:
        current = Price.get_active_tariff(db, price_type)
        if current is not None:
            current.end_date = end_date_for_current

    new_prices = [
        Price(
            price_type=price_type,
            total_price_eur_kwh=total,
            energy_tax_eur_kwh=energy_tax_eur_kwh,
            vat_percent=vat_percent,
            end_date=None,  # these become the current prices
        )
        for price_type, total in (
            (NORMAAL, normaal_total),
            (DAL, dal_total if dal_total is not None else normaal_total),
        )
    ]
    db.add_all(new_prices)
    db.commit()
    for price in new_prices:
        db.refresh(price)
    return new_prices

FIRST_ENERGY_PRICE_VERSION = datetime(2000, 1, 1)  # covers every stored day-ahead period

def energy_price_versions(db: Session) -> list[EnergyPriceVersion]:
    """All versions of the energy price settings, the newest first. Created with the defaults when there are none."""
    versions = db.query(EnergyPriceVersion).order_by(EnergyPriceVersion.valid_from.desc(), EnergyPriceVersion.id.desc()).all()
    if not versions:
        versions = [EnergyPriceVersion(valid_from=FIRST_ENERGY_PRICE_VERSION)]
        db.add(versions[0])
        db.commit()
        db.refresh(versions[0])
    return versions

def pricing_strategies(db: Session) -> list[PricingStrategy]:
    """Every pricing strategy with its enabled flag, in the order of PRICING_STRATEGIES. A missing row is created
    enabled, like the migration does."""
    rows = {row.code: row for row in db.query(PricingStrategy).all()}
    missing = [code for code in PRICING_STRATEGIES if code not in rows]
    for code in missing:
        rows[code] = PricingStrategy(code=code, enabled=True)
        db.add(rows[code])
    if missing:
        db.commit()
        for code in missing:
            db.refresh(rows[code])
    return [rows[code] for code in PRICING_STRATEGIES]

def pricing_strategy_enabled(db: Session, code: str) -> bool:
    """Whether management allows the strategy. A missing row counts as enabled."""
    row = db.get(PricingStrategy, code)
    return row is None or bool(row.enabled)

def energy_price_at(versions: list[EnergyPriceVersion], moment: datetime) -> EnergyPriceVersion:
    """The version that applies at a moment (UTC, without timezone): the newest one that started at or before it.
    Versions are given newest first, as energy_price_versions returns them. A moment before the first version gets the first."""
    return next((version for version in versions if version.valid_from <= moment), versions[-1])

FIRST_STRATEGY_START = date(2000, 1, 1)  # the first row of the schedule covers every day before the others

def pricing_strategy_schedule(db: Session) -> list[PricingStrategySchedule]:
    """The switches between pricing strategies, the latest start date first. Created with the normaal and dal tariffs
    when there are none."""
    rows = db.query(PricingStrategySchedule).order_by(PricingStrategySchedule.start_date.desc()).all()
    if not rows:
        rows = [PricingStrategySchedule(strategy=NORMAAL_DAL, start_date=FIRST_STRATEGY_START)]
        db.add(rows[0])
        db.commit()
        db.refresh(rows[0])
    return rows

def strategy_on(schedule: list[PricingStrategySchedule], day: date) -> str:
    """The pricing strategy in force on a (local) day: the latest switch that started on or before it. The schedule is
    given latest first, as pricing_strategy_schedule returns it. A day before the first switch gets the first."""
    return next((row.strategy for row in schedule if row.start_date <= day), schedule[-1].strategy)

def strategy_in_use(db: Session, day: Optional[date] = None) -> str:
    """The pricing strategy in force on a day, today (Dutch time) by default."""
    return strategy_on(pricing_strategy_schedule(db), day or local_today())

def drop_redundant_switches(db: Session, today: date) -> None:
    """Removes the scheduled switches (after today) that do not change the strategy of the switch before them. Such a
    switch is left behind when a scheduled switch before it is replaced or cancelled."""
    rows = sorted(pricing_strategy_schedule(db), key=lambda row: row.start_date)
    previous = rows[0]
    for row in rows[1:]:
        if row.start_date > today and row.strategy == previous.strategy:
            db.delete(row)
        else:
            previous = row
    db.commit()

def _quarter_hour_start(moment: datetime) -> datetime:
    return moment.replace(minute=moment.minute // 15 * 15, second=0, microsecond=0)

class PriceLookup:
    """The price per kWh that applies at a moment, following the pricing strategy schedule: on a day of the
    normaal and dal strategy the tariff of that time of day, on a day of the day ahead 15 min strategy the market
    price of the 15 minute period with the energy price settings of that moment.

    A day-ahead period without a stored market price falls back to the tariff, so energy is never free because a
    price is missing.

    Of the tariffs of a type that are not ended on a day, the newest wins. Everything is read once, so pricing many
    power logs costs no query per day or period."""

    def __init__(self, db: Session):
        self._db = db
        self._schedule = pricing_strategy_schedule(db)
        self._versions: Optional[list[EnergyPriceVersion]] = None
        self._market: Optional[dict[datetime, float]] = None
        self._prices = {price_type: [] for price_type in TARIFF_TYPES}
        rows = (
            db.query(Price)
            .filter(Price.price_type.in_(TARIFF_TYPES))
            .order_by(Price.created.desc(), Price.id.desc())
            .all()
        )
        for price in rows:
            self._prices[price.price_type].append(price)
        self._by_day = {}

    def on(self, day: date, tariff: str) -> Optional[Price]:
        """The price of the tariff on the day. Without a dal price, dal costs the same as normaal."""
        key = (day, tariff)
        if key not in self._by_day:
            price = self._find(day, tariff)
            if price is None and tariff != NORMAAL:
                price = self._find(day, NORMAAL)
            self._by_day[key] = price
        return self._by_day[key]

    def _find(self, day: date, tariff: str) -> Optional[Price]:
        return next((price for price in self._prices[tariff] if price.end_date is None or price.end_date > day), None)

    def strategy_on(self, day: date) -> str:
        """The pricing strategy in force on a (local) day."""
        return strategy_on(self._schedule, day)

    def tariff_rate_at(self, local: datetime) -> float:
        """The normaal or dal total price per kWh at a moment in local time; 0 if no price is known."""
        price = self.on(local.date(), tariff_at(local))
        return float(price.total_price_eur_kwh) if price else 0.0

    def day_ahead_rate_at(self, local: datetime) -> Optional[float]:
        """The day-ahead total price per kWh of the 15 minute period of a moment in local time, with the energy price
        settings of that period. None when the market price of the period is not stored."""
        if self._market is None:
            self._market = {row.starts_at: row.price_eur_mwh for row in self._db.query(DayAheadPrice)}
            self._versions = energy_price_versions(self._db)
        starts_at = _quarter_hour_start(local.astimezone(timezone.utc).replace(tzinfo=None))
        market = self._market.get(starts_at)
        if market is None:
            return None
        version = energy_price_at(self._versions, starts_at)
        return all_in_price_eur_kwh(market, version.markup_eur_kwh, version.energy_tax_eur_kwh, version.vat_percent)

    def rate_at(self, local: datetime) -> float:
        """The total price per kWh, including energy tax and VAT, at a moment in local time, by the pricing strategy
        of that day; 0 if no price is known."""
        if self.strategy_on(local.date()) == DAY_AHEAD_15MIN:
            rate = self.day_ahead_rate_at(local)
            if rate is not None:
                return rate
        return self.tariff_rate_at(local)


def energy_steps(power_logs):
    """(log, local time, kWh since the previous log) for each log of one charge, in time order.

    The first log counts in full, the others only the increase since the previous one. The charger's counter drops
    now and then (see migration V11); such a step is 0 kWh. A log only needs .created and .energy_kwh, so plain
    query rows work too."""
    import logging

    logger = logging.getLogger(__name__)
    previous = None
    for log in sorted(power_logs, key=lambda x: x.created):
        delta_energy = log.energy_kwh if previous is None else log.energy_kwh - previous
        if delta_energy < 0:
            logger.debug(f"Negative energy increase in power log {getattr(log, 'id', None)}: delta_energy={delta_energy:.4f} kWh, current_energy={log.energy_kwh:.4f} kWh, previous_energy={previous:.4f} kWh")
            delta_energy = 0.0
        previous = log.energy_kwh
        yield log, to_local(log.created), delta_energy


def _priced_steps(power_logs, prices: PriceLookup):
    """(log, kWh rate, cost of the energy since the previous log) for each log, in time order.

    A log only needs .created and .energy_kwh, so plain query rows work too."""
    for log, local, delta_energy in energy_steps(power_logs):
        # Which of the two prices applies depends on the time of day, so it is chosen per power log.
        kwh_rate = prices.rate_at(local)
        delta_cost = float(delta_energy * kwh_rate) if delta_energy and kwh_rate else 0.0
        yield log, kwh_rate, delta_cost


def calculate_power_log_costs(db: Session, power_logs: list, prices: Optional[PriceLookup] = None) -> list:
    """Sets kwh_rate and delta_power_cost on each power log, from the price active at the time."""
    if not power_logs:
        return power_logs
    for log, kwh_rate, delta_cost in _priced_steps(power_logs, prices or PriceLookup(db)):
        log.kwh_rate = kwh_rate
        log.delta_power_cost = delta_cost
    return power_logs


def total_power_log_cost(power_logs, prices: PriceLookup) -> float:
    """What the energy of a charge costs: the sum of the delta_power_cost of its logs."""
    return sum(delta_cost for _, _, delta_cost in _priced_steps(power_logs, prices))

# Charging Profile CRUD operations
def create_charging_profile(db: Session, profile: ChargingProfileCreate) -> ChargingProfile:
    db_profile = ChargingProfile(
        name=profile.name,
        profile_type=ProfileType(profile.profile_type),
        max_current=profile.max_current
    )
    db.add(db_profile)
    db.commit()
    db.refresh(db_profile)
    return db_profile

def get_charging_profiles(db: Session, skip: int = 0, limit: int = 100) -> List[ChargingProfile]:
    return db.query(ChargingProfile).offset(skip).limit(limit).all()

def get_charging_profile(db: Session, profile_id: int) -> Optional[ChargingProfile]:
    return db.query(ChargingProfile).filter(ChargingProfile.id == profile_id).first()

def update_charging_profile(db: Session, profile_id: int, profile: ChargingProfileUpdate) -> Optional[ChargingProfile]:
    db_profile = get_charging_profile(db, profile_id)
    if not db_profile:
        return None
    
    update_data = profile.dict(exclude_unset=True)
    
    # Convert string values to enums if provided
    if "profile_type" in update_data:
        update_data["profile_type"] = ProfileType(update_data["profile_type"])
    if "status" in update_data:
        update_data["status"] = ProfileStatus(update_data["status"])
    
    for field, value in update_data.items():
        setattr(db_profile, field, value)
    
    db_profile.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(db_profile)
    return db_profile

def inactivate_charging_profile(db: Session, profile_id: int) -> Optional[ChargingProfile]:
    db_profile = get_charging_profile(db, profile_id)
    if not db_profile:
        return None
    
    db_profile.status = ProfileStatus.INACTIVE
    db_profile.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(db_profile)
    return db_profile

def reactivate_charging_profile(db: Session, profile_id: int) -> Optional[ChargingProfile]:
    db_profile = get_charging_profile(db, profile_id)
    if not db_profile:
        return None
    
    db_profile.status = ProfileStatus.DRAFT
    db_profile.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(db_profile)
    return db_profile