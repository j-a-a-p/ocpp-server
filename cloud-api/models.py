from sqlalchemy import Boolean, Column, Integer, String, ForeignKey, DateTime, Enum, Float, Date, Index, literal
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from database import Base
from pricing import net_price_eur_kwh, vat_eur_kwh
from tariff import local_today
from datetime import datetime, date
from typing import Optional
import enum
import re

class ResidentStatus(enum.Enum):
    INVITED = "invited"
    ACTIVE = "active"

class Role(str, enum.Enum):
    """What an account may do. An account has one or more roles, stored as a comma separated list.

    MANAGER:  use the management portal and invite people.
    RESIDENT: has an address, can charge and can invite household members.
    """
    MANAGER = "manager"
    RESIDENT = "resident"


def parse_roles(value: str | None) -> list[str]:
    """The role names in a stored roles value, e.g. 'manager,resident' -> ['manager', 'resident']."""
    return [name for name in (value or "").split(",") if name]


def format_roles(roles) -> str:
    """The value to store for some roles: validated, without duplicates, sorted, no spaces."""
    return ",".join(sorted({Role(role).value for role in roles}))


class ProfileType(enum.Enum):
    # Legacy: profiles that management could create before the profiles became factory provided. Not used.
    MAX_CURRENT = "max_current"
    # A daily schedule of power limits in kW. See charging_profile_periods.
    POWER_SCHEDULE = "power_schedule"
    # Charges in the hours that the sun shines, at the full power of its one period. See sunshine_hours.
    SUNSHINE = "sunshine"

# The types that residents can choose and that the portals show.
FACTORY_PROFILE_TYPES = (ProfileType.POWER_SCHEDULE, ProfileType.SUNSHINE)

class ProfileStatus(enum.Enum):
    DRAFT = "Draft"
    ACTIVE = "Active"
    INACTIVE = "Inactive"

class ChargingProfilePeriod(Base):
    """One slice of a daily power schedule: the limit holds from start_minute until the next slice."""
    __tablename__ = "charging_profile_periods"

    id = Column(Integer, primary_key=True)
    profile_id = Column(Integer, ForeignKey("charging_profiles.id", ondelete="CASCADE"), nullable=False)
    # Minutes after local midnight, 0 up to but not including 1440.
    start_minute = Column(Integer, nullable=False)
    # Charging power in kW. 0 means the car is not charged.
    limit_kw = Column(Float, nullable=False)

    profile = relationship("ChargingProfile", back_populates="periods")

class ChargingProfile(Base):
    __tablename__ = "charging_profiles"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    profile_type = Column(Enum(ProfileType), nullable=False)
    status = Column(Enum(ProfileStatus), default=ProfileStatus.DRAFT)
    max_current = Column(Float, nullable=True)  # For max_current profile type
    # The profile a resident uses until they choose another one. At most one row has this set.
    is_default = Column(Boolean, nullable=False, default=False, server_default="0")
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    periods = relationship(
        "ChargingProfilePeriod",
        back_populates="profile",
        cascade="all, delete-orphan",
        order_by=ChargingProfilePeriod.start_minute,
    )

class Location(Base):
    """A fixed place where a household lives, maintained by management.

    A location is an address (street, house number, suffix, zip code, city), a description (like "Unit A") or both.
    The description tells apart the locations that share an address.
    """
    __tablename__ = "locations"

    id = Column(Integer, primary_key=True, index=True)
    street_name = Column(String, nullable=True)
    house_number = Column(String, nullable=True)
    house_number_suffix = Column(String, nullable=True)
    zip_code = Column(String, nullable=True)
    city = Column(String, nullable=True)
    description = Column(String, nullable=True)

    households = relationship("Household", back_populates="location")

    @property
    def address(self) -> str | None:
        """Street and number, like "Hoofdstraat 12 A", without zip code and city. None without a street."""
        if not self.street_name:
            return None
        number = " ".join(part for part in (self.house_number, self.house_number_suffix) if part)
        return " ".join(part for part in (self.street_name, number) if part)

    @property
    def label(self) -> str:
        """What to show for the location, using what is known: "Hoofdstraat 12 A", "Unit A", or both as
        "Hoofdstraat 12 A, Unit A"."""
        return ", ".join(part for part in (self.address, self.description) if part) or "Unknown location"

    @property
    def sort_key(self) -> tuple:
        """By street, then house number as a number (2 before 12), suffix and description. Locations that are
        only a description come last."""
        return (
            self.street_name is None,
            (self.street_name or "").casefold(),
            _number_key(self.house_number),
            (self.house_number_suffix or "").casefold(),
            (self.description or "").casefold(),
        )

    @staticmethod
    def identity_of(street_name, house_number, house_number_suffix, description) -> tuple[str, str, str, str]:
        """What makes two locations the same one: street, number, suffix and description, ignoring case."""
        return tuple((part or "").casefold() for part in (street_name, house_number, house_number_suffix, description))

    @property
    def identity(self) -> tuple[str, str, str, str]:
        return self.identity_of(self.street_name, self.house_number, self.house_number_suffix, self.description)


def _number_key(house_number: str | None) -> tuple[int, str]:
    digits = re.match(r"\d+", house_number or "")
    return (int(digits.group()) if digits else 0, (house_number or "").casefold())


class Household(Base):
    """One tenancy at a location, with a start date, optional end date, and one main member.

    The main member is the first resident of the household, receives invoices and updates, and can invite
    household members. Setting end_date ends the residency for the entire household.
    """
    __tablename__ = "households"

    id = Column(Integer, primary_key=True, index=True)
    # Required. The table allows null only because SQLite could not add the column as NOT NULL (migration V21).
    location_id = Column(Integer, ForeignKey("locations.id"), nullable=False)
    start_date = Column(Date, nullable=True)
    end_date = Column(Date, nullable=True)

    location = relationship("Location", back_populates="households")
    members = relationship("Resident", back_populates="household")

    def state_on(self, day: date) -> str:
        """'upcoming' before start_date, 'ended' after end_date, otherwise 'active'."""
        if self.end_date is not None and day > self.end_date:
            return "ended"
        if self.start_date is not None and day < self.start_date:
            return "upcoming"
        return "active"

    def can_charge_on(self, day: date) -> bool:
        return self.state_on(day) == "active"

    @property
    def main_member(self):
        return next((member for member in self.members if member.is_main_member), None)


class Resident(Base):
    __tablename__ = "residents"

    id = Column(Integer, primary_key=True, index=True)
    full_name = Column(String, index=True)
    email = Column(String, unique=True, index=True)
    status = Column(Enum(ResidentStatus), default=ResidentStatus.INVITED)
    invite_token = Column(String, unique=True, nullable=True)
    invite_expires_at = Column(DateTime, nullable=True)
    login_token = Column(String, unique=True, nullable=True)
    login_expires_at = Column(DateTime, nullable=True)
    # Comma separated role names, see Role. Use has_role / set_roles, and has_role_sql in queries.
    roles = Column(String, nullable=False, default="", server_default="")
    household_id = Column(Integer, ForeignKey("households.id"), nullable=True)
    # True for the first resident of a household: receives invoices and updates, can invite household members.
    is_main_member = Column(Boolean, nullable=False, default=False, server_default="0")
    # The charging profile this resident picked. NULL means the default profile (standard).
    charging_profile_id = Column(Integer, ForeignKey("charging_profiles.id", ondelete="SET NULL"), nullable=True)

    household = relationship("Household", back_populates="members")
    cards = relationship("Card", back_populates="resident")
    auth_sessions = relationship(
        "AuthSession",
        back_populates="resident",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    @property
    def role_names(self) -> list[str]:
        return parse_roles(self.roles)

    def has_role(self, role: Role) -> bool:
        return role.value in self.role_names

    def set_roles(self, roles) -> None:
        self.roles = format_roles(roles)

    @property
    def location(self):
        return self.household.location if self.household else None

    @property
    def location_id(self) -> int | None:
        return self.household.location_id if self.household else None

    @property
    def residency_start_date(self) -> date | None:
        return self.household.start_date if self.household else None

    @property
    def residency_end_date(self) -> date | None:
        return self.household.end_date if self.household else None

    def residency_state_on(self, day: date) -> str | None:
        if not self.household:
            return None
        return self.household.state_on(day)

    @property
    def residency_state(self) -> str | None:
        return self.residency_state_on(local_today())

    def can_charge_on(self, day: date) -> bool:
        return (
            self.status == ResidentStatus.ACTIVE
            and self.has_role(Role.RESIDENT)
            and self.household is not None
            and self.household.can_charge_on(day)
        )

    @property
    def is_household_member(self) -> bool:
        return self.household_id is not None and not self.is_main_member

    @property
    def household_head_id(self) -> int | None:
        if not self.is_household_member or not self.household:
            return None
        main = self.household.main_member
        return main.id if main else None

    @classmethod
    def has_role_sql(cls, role: Role):
        """SQL condition: the account has this role. Matches whole role names, not parts of them."""
        return (literal(",") + cls.roles + literal(",")).like(f"%,{role.value},%")


class AuthSession(Base):
    """A device that is signed in. The JWT `jti` is `token_id`."""

    __tablename__ = "auth_sessions"
    __table_args__ = (
        Index("idx_auth_sessions_token_id", "token_id", unique=True),
        Index("idx_auth_sessions_resident_id", "resident_id"),
    )

    id = Column(Integer, primary_key=True)
    resident_id = Column(Integer, ForeignKey("residents.id", ondelete="CASCADE"), nullable=False)
    token_id = Column(String, nullable=False)
    device_name = Column(String, nullable=False)
    created = Column(DateTime, nullable=False)
    last_used_at = Column(DateTime, nullable=False)
    expires_at = Column(DateTime, nullable=False)

    resident = relationship("Resident", back_populates="auth_sessions")


class Card(Base):
    __tablename__ = "cards"

    #TODO at some point you want to add a tenant id to this key
    rfid = Column(String, primary_key=True, index=True)  # Using RFID as primary key
    name = Column(String, nullable=False)  # Card name for display
    resident_id = Column(Integer, ForeignKey("residents.id", ondelete="RESTRICT"))
    # A manager can switch a card off: it stays registered but cannot start a charge.
    enabled = Column(Boolean, nullable=False, default=True, server_default="1")
    # A card that a resident added from the portal is on trial until this moment (UTC): without a charge by then
    # it is offboarded, see onboarding.py. None for a card that is not on trial.
    onboarding_expires_at = Column(DateTime, nullable=True)

    resident = relationship("Resident", back_populates="cards")
    charge_transactions = relationship("ChargeTransaction", back_populates="card")

class ChargeTransaction(Base):
    __tablename__ = "charge_transactions"

    id = Column(Integer, primary_key=True, index=True)
    station_id = Column(String, nullable=False)
    rfid = Column(String, ForeignKey("cards.rfid"), nullable=False)
    created = Column(DateTime(timezone=True), server_default=func.now())
    final_energy_kwh = Column(Float, nullable=True)

    card = relationship("Card", back_populates="charge_transactions")
    power_logs = relationship("PowerLog", back_populates="charge_transaction")
    # The profiles the charge ran on, the starting profile first.
    profiles = relationship(
        "ChargeTransactionProfile",
        back_populates="charge_transaction",
        order_by="ChargeTransactionProfile.id",
    )

    @property
    def starting_profile(self) -> Optional[str]:
        """The name of the profile the charge started on, None for a charge that did not record it."""
        return self.profiles[0].name if self.profiles else None

class ChargeTransactionProfile(Base):
    """A charging profile that a charge ran on. Written by the station controller when it sends the profile to the
    charger: at the start, and again when the resident switches profile. The first row of a charge is the starting
    profile."""
    __tablename__ = "charge_transaction_profiles"

    id = Column(Integer, primary_key=True)
    charge_transaction_id = Column(Integer, ForeignKey("charge_transactions.id", ondelete="CASCADE"), nullable=False)
    charging_profile_id = Column(Integer, ForeignKey("charging_profiles.id", ondelete="RESTRICT"), nullable=False)
    started_at = Column(DateTime, nullable=False, server_default=func.now())

    charge_transaction = relationship("ChargeTransaction", back_populates="profiles")
    profile = relationship("ChargingProfile")

    @property
    def profile_id(self) -> int:
        return self.charging_profile_id

    @property
    def name(self) -> str:
        return self.profile.name

class PowerLog(Base):
    __tablename__ = "power_logs"

    id = Column(Integer, primary_key=True, index=True)
    charge_transaction_id = Column(Integer, ForeignKey("charge_transactions.id"), nullable=False)
    created = Column(DateTime(timezone=True), server_default=func.now())
    power_kw = Column(Float, nullable=False)
    energy_kwh = Column(Float, nullable=False)

    charge_transaction = relationship("ChargeTransaction", back_populates="power_logs")

class RefusedCard(Base):
    __tablename__ = "refused_cards"

    id = Column(Integer, primary_key=True, index=True)
    rfid = Column(String, nullable=False)
    station_id = Column(String, nullable=False)
    created = Column(DateTime(timezone=True), server_default=func.now())

class StationConnection(Base):
    """One WebSocket connection of a charging station. Written by the station controller, times are UTC.

    A row without disconnected_at is open: the station is connected now, or it was when the station
    controller stopped. last_seen_at is the last message of the station (the heartbeat), so it tells
    the two apart.
    """
    __tablename__ = "station_connections"

    id = Column(Integer, primary_key=True, index=True)
    station_id = Column(String, nullable=False)
    connected_at = Column(DateTime, nullable=False, server_default=func.now())
    last_seen_at = Column(DateTime, nullable=False, server_default=func.now())
    disconnected_at = Column(DateTime, nullable=True)

class PriceType(str, enum.Enum):
    """The tariffs: a price per kWh for the time of day."""
    NORMAAL = "normaal"  # weekdays from 07:00 to 21:00 Dutch time
    DAL = "dal"  # the weekend and from 21:00 to 07:00


TARIFF_TYPES = (PriceType.NORMAAL.value, PriceType.DAL.value)


class Price(Base):
    """A tariff per kWh (normaal or dal), with the total including energy tax and VAT and the two taxes in it.
    The net price (excluding both) is calculated, see pricing.py.

    A tariff has an end_date: the one without an end date is the current one. Tariffs change about once a year.
    """
    __tablename__ = "prices"

    id = Column(Integer, primary_key=True, index=True)
    price_type = Column(String, nullable=False)
    end_date = Column(Date, nullable=True)
    total_price_eur_kwh = Column(Float, nullable=False)
    energy_tax_eur_kwh = Column(Float, nullable=False, default=0, server_default="0")
    vat_percent = Column(Float, nullable=False, default=21, server_default="21")
    created = Column(DateTime(timezone=True), server_default=func.now())

    @property
    def net_price_eur_kwh(self) -> float:
        """The price excluding energy tax and VAT."""
        return net_price_eur_kwh(self.total_price_eur_kwh, self.energy_tax_eur_kwh, self.vat_percent)

    @property
    def vat_eur_kwh(self) -> float:
        """The VAT in the total price."""
        return vat_eur_kwh(self.total_price_eur_kwh, self.vat_percent)

    @classmethod
    def active_tariffs(cls, db_session, price_type):
        """The tariffs of a type that are not ended yet, oldest first: the first one is in force now, a later one
        has been announced with a start date in the future."""
        today = date.today()
        return db_session.query(cls).filter(
            cls.price_type == price_type,
            (cls.end_date.is_(None)) | (cls.end_date > today),
        ).order_by(cls.id).all()

    @classmethod
    def get_active_tariff(cls, db_session, price_type):
        """The tariff of the type that is in force now (no end_date or a future end_date)."""
        active = cls.active_tariffs(db_session, price_type)
        return active[0] if active else None


class DayAheadPrice(Base):
    """The day-ahead market price of one 15-minute period of the Dutch bidding zone, in EUR/MWh: the precise log as
    published. starts_at is the UTC start of the period, stored without timezone like the other tables.
    Nothing is added to it here; the energy price settings give the price per kWh, see EnergyPriceVersion."""
    __tablename__ = "day_ahead_prices"

    id = Column(Integer, primary_key=True, index=True)
    starts_at = Column(DateTime, nullable=False, unique=True)
    price_eur_mwh = Column(Float, nullable=False)
    fetched_at = Column(DateTime, nullable=False, server_default=func.now())


class EnergyPriceVersion(Base):
    """One version of the energy price settings. It applies from valid_from (UTC, the start of a 15 minute period)
    until the next version, so every day-ahead period is priced with the settings that applied when it started.

    The markup, energy tax and VAT are what is added to the day-ahead market price; the markup and the energy tax
    are per kWh and exclude VAT, vat_percent is applied over both.

    price_type is legacy: it is no longer read. The strategy in use is decided per day by PricingStrategySchedule.
    """
    __tablename__ = "energy_price_versions"

    id = Column(Integer, primary_key=True, index=True)
    valid_from = Column(DateTime, nullable=False, unique=True)
    price_type = Column(String, nullable=False, default="normaal_dal", server_default="normaal_dal")
    energy_target_kwh = Column(Float, nullable=False, default=0, server_default="0")
    deadline_time = Column(String, nullable=False, default="07:00", server_default="07:00")  # local time, HH:MM
    markup_eur_kwh = Column(Float, nullable=False, default=0, server_default="0")
    energy_tax_eur_kwh = Column(Float, nullable=False, default=0, server_default="0")
    vat_percent = Column(Float, nullable=False, default=21, server_default="21")
    created = Column(DateTime, nullable=False, server_default=func.now())


NORMAAL_DAL = "normaal_dal"
DAY_AHEAD_15MIN = "day_ahead_15min"
PRICING_STRATEGIES = (NORMAAL_DAL, DAY_AHEAD_15MIN)


class PricingStrategy(Base):
    """A pricing strategy that management can switch on or off. The strategy in use (the price_type of the current
    EnergyPriceVersion) must be enabled. A missing row counts as enabled."""
    __tablename__ = "pricing_strategies"

    code = Column(String, primary_key=True)
    enabled = Column(Boolean, nullable=False, default=True, server_default="1")
    updated_at = Column(DateTime, nullable=False, server_default=func.now())


class PricingStrategySchedule(Base):
    """A switch to a pricing strategy from a day on (local, Dutch time). The strategy in force on a day is the row
    with the latest start_date on or before it. A row with a start_date after today is a scheduled switch."""
    __tablename__ = "pricing_strategy_schedule"

    id = Column(Integer, primary_key=True, index=True)
    strategy = Column(String, nullable=False)
    start_date = Column(Date, nullable=False, unique=True)
    created = Column(DateTime, nullable=False, server_default=func.now())


class Settings(Base):
    """The general settings, one row (id 1). petrol_price_eur_liter is what a liter of petrol costs: the resident
    portal compares what a resident paid for charging with what the same energy would cost in a petrol car.

    latitude and longitude are where the chargers are, in degrees. They tell where to look up the sunshine for the
    sunshine charging profile. Both are empty until management sets the location."""
    __tablename__ = "settings"

    id = Column(Integer, primary_key=True)
    petrol_price_eur_liter = Column(Float, nullable=False, default=2.0, server_default="2.0")
    latitude = Column(Float, nullable=True)
    longitude = Column(Float, nullable=True)
    updated_at = Column(DateTime, nullable=False, server_default=func.now())


class SunshineHour(Base):
    """How strong the sun is (or is forecast to be) in one hour at the location of the settings.

    starts_at is the UTC start of the hour. irradiance_w_m2 is the average shortwave radiation of that hour.
    The whole table is replaced with every retrieval, see sunshine.py."""
    __tablename__ = "sunshine_hours"

    id = Column(Integer, primary_key=True)
    starts_at = Column(DateTime, nullable=False, unique=True)
    irradiance_w_m2 = Column(Float, nullable=False)
    fetched_at = Column(DateTime, nullable=False, server_default=func.now())


class StationMaxPower(Base):
    """The maximum charging power of a station in kW, as the station controller reports it when it connects."""
    __tablename__ = "station_max_power"

    station_id = Column(String, primary_key=True)
    max_power_kw = Column(Float, nullable=False)
    reported_at = Column(DateTime, nullable=False, server_default=func.now())