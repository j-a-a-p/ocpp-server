from pydantic import BaseModel, Field, field_validator, model_validator
from datetime import datetime, date
from typing import Optional, List, Literal
from models import Role, parse_roles

class ResidentFields(BaseModel):
    """What a manager enters about an account. A resident needs a location, a manager who is not a resident does not."""
    full_name: str = Field(min_length=1)
    roles: List[Role] = Field(min_length=1)
    location_id: Optional[int] = None

    @model_validator(mode="after")
    def residents_need_a_location(self):
        if Role.RESIDENT in self.roles and self.location_id is None:
            raise ValueError("A resident needs a location")
        return self

class ResidentCreate(ResidentFields):
    email: str
    residency_start_date: Optional[date] = None

    @model_validator(mode="after")
    def residents_need_a_start_date(self):
        if Role.RESIDENT in self.roles and self.residency_start_date is None:
            raise ValueError("A resident needs a residency start date")
        return self

class ResidentUpdate(ResidentFields):
    residency_start_date: Optional[date] = None

class HouseholdMemberCreate(BaseModel):
    full_name: str = Field(min_length=1)
    email: str

class HouseholdTerminationUpdate(BaseModel):
    end_date: Optional[date] = None

class HouseholdUpdate(BaseModel):
    """What a manager can change of a household: the location and the residency dates."""
    location_id: int
    start_date: Optional[date] = None
    end_date: Optional[date] = None

def _clean(value: Optional[str]) -> Optional[str]:
    """Trimmed, with single spaces. Empty becomes None."""
    return " ".join((value or "").split()) or None

class LocationFields(BaseModel):
    """What a manager enters about a location: an address, a description, or both."""
    street_name: Optional[str] = None
    house_number: Optional[str] = None
    house_number_suffix: Optional[str] = None
    zip_code: Optional[str] = None
    city: Optional[str] = None
    description: Optional[str] = None

    @model_validator(mode="after")
    def a_location_is_known_by_its_address_or_description(self):
        for name in ("street_name", "house_number", "house_number_suffix", "zip_code", "city", "description"):
            setattr(self, name, _clean(getattr(self, name)))
        if not self.street_name and not self.description:
            raise ValueError("A location needs a street name or a description")
        if self.house_number and not self.street_name:
            raise ValueError("A house number needs a street name")
        if self.house_number_suffix and not self.house_number:
            raise ValueError("A house number suffix needs a house number")
        if (self.zip_code or self.city) and not self.street_name:
            raise ValueError("A zip code and a city need a street name")
        return self

class LocationCreate(LocationFields):
    pass

class LocationUpdate(LocationFields):
    pass

class LocationInfo(BaseModel):
    """A location as shown with a household, a resident or a charge. The label is what to display."""
    id: int
    street_name: Optional[str] = None
    house_number: Optional[str] = None
    house_number_suffix: Optional[str] = None
    zip_code: Optional[str] = None
    city: Optional[str] = None
    description: Optional[str] = None
    label: str

    class Config:
        from_attributes = True

class LocationResponse(LocationInfo):
    household_count: int  # all households ever connected to the location
    current_household_id: Optional[int] = None  # the household that lives there today, if any
    # Where the location stands with its main member: "active" (account activated), "invited" (invitation sent and
    # still valid), "expired" (invitation sent, no longer valid) or "not_invited" (no household to come or running).
    invitation: Literal["active", "invited", "expired", "not_invited"] = "not_invited"
    # The main member of the household that lives there today, else of the one that starts next. Only set with an invitation.
    main_member_id: Optional[int] = None
    main_member_name: Optional[str] = None
    main_member_email: Optional[str] = None

class HouseholdMemberResponse(BaseModel):
    id: int
    full_name: str
    email: str
    status: str
    is_main_member: bool

class HouseholdResponse(BaseModel):
    id: int
    location_id: int
    location: LocationInfo
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    state: str  # "upcoming", "active" or "ended", today
    members: List[HouseholdMemberResponse]  # the main member first
    last_charged_at: Optional[datetime] = None  # UTC, the last charge of any member that delivered energy
    charging: bool  # charged in the last 30 days

class HouseholdChange(BaseModel):
    household_id: int
    location: str  # the label of the location
    change: str  # "starts" or "ends"
    date: date
    main_member_name: Optional[str] = None
    member_count: int

class HouseholdSummaryResponse(BaseModel):
    active_households: int  # the residency is on today
    upcoming_households: int  # starts after today
    ended_households: int
    charging_households: int  # charged in the last activity_days days
    activity_days: int
    change_window_days: int
    changes: List[HouseholdChange]  # starts and ends within change_window_days of today, in date order

class ResidentResponse(BaseModel):
    id: int
    full_name: str
    email: str
    status: str
    roles: List[str] = []
    location_id: Optional[int] = None
    location: Optional[LocationInfo] = None
    household_id: Optional[int] = None
    is_main_member: bool = False
    household_head_id: Optional[int] = None
    residency_start_date: Optional[date] = None
    residency_end_date: Optional[date] = None
    residency_state: Optional[str] = None
    invite_expires_at: Optional[datetime] = None
    deleted_at: Optional[datetime] = None

    @field_validator("roles", mode="before")
    @classmethod
    def roles_from_the_stored_value(cls, value):
        return parse_roles(value) if isinstance(value, str) else value

    class Config:
        from_attributes = True

class CardBase(BaseModel):
    rfid: str
    name: str
    resident_id: int

class CardResponse(CardBase):
    enabled: bool = True

    class Config:
        from_attributes = True

class OwnCardResponse(CardResponse):
    """A card as its owner sees it. While the card is on trial, onboarding_expires_at (UTC) is the moment a charge
    must have started by: otherwise the card is offboarded."""
    onboarding_expires_at: Optional[datetime] = None

class CardUpdate(BaseModel):
    name: str

class CardEnabledUpdate(BaseModel):
    enabled: bool

class RefusedCardBase(BaseModel):
    rfid: str
    station_id: str

class RefusedCardResponse(RefusedCardBase):
    id: int
    timestamp: datetime

    class Config:
        from_attributes = True

class PowerLogBase(BaseModel):
    power_kw: float
    energy_kwh: float

class PowerLogResponse(PowerLogBase):
    id: int
    charge_transaction_id: int
    created: datetime
    delta_power_cost: Optional[float] = None
    kwh_rate: Optional[float] = None

    class Config:
        from_attributes = True

class PowerLogWithProfileResponse(PowerLogResponse):
    """A power log with the profile its charge started on (None when the charge did not record it)."""
    starting_profile: Optional[str] = None

class PowerLogPeriodSummary(BaseModel):
    total_records: int
    total_hours: float
    total_kwh: float
    max_power_kw: float
    avg_power_kw: float

class PowerLogMonthSummary(PowerLogPeriodSummary):
    year: int
    month: int  # 1 is January
    month_name: str

class PowerLogHourlyYear(BaseModel):
    year: int
    hourly_kwh: List[float]  # 24 values: the energy charged in each hour of the day (local time)

class PowerLogProfileEnergy(BaseModel):
    profile: Optional[str] = None  # the name of the charging profile; None for charges that did not record one
    kwh: float

class PowerLogAnalyticsResponse(BaseModel):
    current_year_summary: PowerLogPeriodSummary
    # The energy of the current year per charging profile the charges ran on, "not recorded" (None) last.
    current_year_kwh_by_profile: List[PowerLogProfileEnergy] = []
    monthly_data: List[PowerLogMonthSummary]  # the last twelve months, newest first
    hourly_by_year: List[PowerLogHourlyYear]  # the last three years with logs, oldest first

class StationPeriod(BaseModel):
    start: datetime  # UTC
    end: datetime  # UTC, "now" while the station is still online

class StationStatusResponse(BaseModel):
    station_id: str
    online: bool
    connected_since: Optional[datetime] = None  # only while online
    last_seen: datetime  # the last message of the station, or when it disconnected
    first_seen: datetime  # the first time the station connected
    uptime_percent: Optional[float] = None  # of the window, counted from the first connection when that is later
    connections: int  # how many times it came online in the window
    online_periods: List[StationPeriod]  # in time order, never overlapping, cut off at the window

class StationOverviewResponse(BaseModel):
    generated_at: datetime
    window_start: datetime
    window_hours: int
    online_count: int
    stations: List[StationStatusResponse]  # by station id

class ChargeTransactionBase(BaseModel):
    station_id: str
    rfid: str

class ChargeTransactionProfileResponse(BaseModel):
    """A charging profile a charge ran on."""
    profile_id: int
    name: str
    started_at: datetime  # UTC, when the profile was sent to the charger

    class Config:
        from_attributes = True

class ChargeTransactionResponse(ChargeTransactionBase):
    id: int
    created: datetime
    final_energy_kwh: Optional[float] = None
    power_logs: List[PowerLogResponse] = []
    card_name: Optional[str] = None
    # The profiles the charge ran on, the starting profile first. Empty for charges from before profiles were recorded.
    profiles: List[ChargeTransactionProfileResponse] = []
    starting_profile: Optional[str] = None

    class Config:
        from_attributes = True

class PriceResponse(BaseModel):
    """A price per kWh of any price type, with the split that makes the types comparable: the total including
    energy tax and VAT, the two taxes in it, and the net price excluding both (calculated)."""
    id: int
    price_type: str  # "normaal", "dal" or "day_ahead_15min"
    total_price_eur_kwh: float
    energy_tax_eur_kwh: float
    vat_percent: float
    vat_eur_kwh: float  # calculated: the VAT in the total price
    net_price_eur_kwh: float  # calculated: the price excluding energy tax and VAT
    end_date: Optional[date] = None
    created: datetime

    class Config:
        from_attributes = True

class ActiveChargingCostResponse(BaseModel):
    """The prices in force now. The first fields are the prices as the resident app reads them."""
    id: int
    kwh_price: float  # tariff "normaal", including energy tax and VAT
    kwh_price_dal: Optional[float] = None  # tariff "dal": weekend and 21:00-07:00
    end_date: Optional[date] = None
    created: datetime
    current_tariff: str  # "normaal" or "dal", the one that applies right now
    current_kwh_price: float  # the price that applies right now
    normaal: PriceResponse
    dal: PriceResponse  # the normaal price when there is no separate dal price

class ChargingCostCreate(BaseModel):
    """A new normaal and dal price. The prices include energy tax and VAT, as entered today; the net price is calculated."""
    kwh_price: float  # tariff "normaal"
    kwh_price_dal: Optional[float] = None  # tariff "dal"; the same as normaal when left out
    start_date: date
    energy_tax_eur_kwh: float = 0  # the energy tax in the prices, per kWh excluding VAT
    vat_percent: float = 21

class ChargingProfilePeriodResponse(BaseModel):
    """One slice of a daily power schedule. The limit holds from start_minute until the next slice."""
    start_minute: int
    limit_kw: float

    class Config:
        from_attributes = True

class ChargingProfileResponse(BaseModel):
    """A factory provided charging profile, as the management portal shows it. Profiles cannot be changed."""
    id: int
    name: str
    profile_type: str
    status: str
    is_default: bool = False
    # What the profile does, in a sentence.
    summary: str
    # Why residents cannot choose the profile right now. None when they can.
    unavailable_reason: Optional[str] = None
    periods: List[ChargingProfilePeriodResponse] = Field(default_factory=list)

class MyChargingProfileChoice(BaseModel):
    """A profile a resident can charge with."""
    id: int
    name: str
    summary: str

class MyChargingProfileResponse(BaseModel):
    """The profiles a resident can pick, and the one that applies now."""
    selected_id: int
    profiles: List[MyChargingProfileChoice]

class MyChargingProfileUpdate(BaseModel):
    profile_id: int

def _check_deadline_time(value: str) -> str:
    try:
        datetime.strptime(value, "%H:%M")
    except ValueError:
        raise ValueError("deadline_time must be a time of day as HH:MM")
    return value

class EnergyPriceUpdate(BaseModel):
    """The energy price settings of the day-ahead strategy. The markup and the energy tax are in EUR/kWh and exclude
    VAT. Which strategy is used is not set here but per day, see the pricing strategy schedule."""
    energy_target_kwh: float = Field(ge=0)
    deadline_time: str  # local time, HH:MM
    markup_eur_kwh: float = Field(ge=0)
    energy_tax_eur_kwh: float = Field(ge=0)
    vat_percent: float = Field(ge=0, le=100)

    @field_validator("deadline_time")
    @classmethod
    def deadline_is_a_time_of_day(cls, value: str) -> str:
        return _check_deadline_time(value)

class EnergyPriceResponse(EnergyPriceUpdate):
    price_type: Literal["normaal_dal", "day_ahead_15min"]  # the strategy in use today, read only
    updated_at: datetime
    # The maximum power of the charging stations (the lowest one, to be safe for all). Read only: the station reports it.
    max_power_kw: Optional[float] = None

class ChargingNowResponse(BaseModel):
    """Whether the signed-in resident is charging right now, and the price per kWh of the active pricing strategy."""
    charging: bool
    price_type: Literal["normaal_dal", "day_ahead_15min"]
    rate_eur_kwh: Optional[float] = None  # None when the day-ahead price of the current period is not stored yet
    tariff: Optional[Literal["normaal", "dal"]] = None  # set for the normaal and dal strategy: which tariff applies now

class SettingsUpdate(BaseModel):
    """A change of the general settings. Only the fields that are sent are changed.

    The location is two fields that go together: both a number, or both null to remove the location."""
    petrol_price_eur_liter: Optional[float] = Field(default=None, gt=0)
    latitude: Optional[float] = Field(default=None, ge=-90, le=90)
    longitude: Optional[float] = Field(default=None, ge=-180, le=180)

    @model_validator(mode="after")
    def settings_are_complete(self):
        sent = self.model_fields_set
        if "petrol_price_eur_liter" in sent and self.petrol_price_eur_liter is None:
            raise ValueError("The petrol price cannot be empty")
        if ("latitude" in sent or "longitude" in sent) and (self.latitude is None) != (self.longitude is None):
            raise ValueError("The location needs a latitude and a longitude")
        return self

class SettingsResponse(BaseModel):
    petrol_price_eur_liter: float
    # Where the chargers are. None until management sets the location. The sunshine profile needs it.
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    updated_at: datetime

class PricingStrategyUpdate(BaseModel):
    """Switches a pricing strategy on or off."""
    enabled: bool

class PricingStrategyResponse(PricingStrategyUpdate):
    code: Literal["normaal_dal", "day_ahead_15min"]
    in_use: bool  # the strategy in force today
    scheduled_from: Optional[date] = None  # the day a scheduled switch to this strategy starts
    updated_at: datetime

class PricingStrategyScheduleCreate(BaseModel):
    """Switch to a strategy from a day on (local date)."""
    strategy: Literal["normaal_dal", "day_ahead_15min"]
    start_date: date

class PricingStrategyScheduleResponse(PricingStrategyScheduleCreate):
    id: int
    status: Literal["past", "current", "scheduled"]  # current: in force today; scheduled: starts after today
    created: datetime

class DayAheadPeriodResponse(BaseModel):
    starts_at: datetime  # UTC, the start of a 15 minute period
    market_price_eur_mwh: float  # the day-ahead market price as published
    net_price_eur_kwh: float  # calculated: market price plus markup, excluding energy tax and VAT
    energy_tax_eur_kwh: float
    vat_percent: float
    vat_eur_kwh: float  # calculated
    total_price_eur_kwh: float  # including energy tax and VAT
    planned_power_kw: Optional[float] = None  # day ahead 15 min only, within the window up to the deadline
    planned_energy_kwh: Optional[float] = None

class DayAheadPricesResponse(BaseModel):
    price_type: str  # the price type in use: "normaal_dal" or "day_ahead_15min"
    window_start: datetime  # UTC, the start of the first period
    window_end: datetime  # UTC, exclusive
    deadline: Optional[datetime] = None  # UTC, the next deadline of the day ahead plan
    prices_until: Optional[datetime] = None  # UTC, the end of the last stored period; before the deadline means the plan is partial
    target_kwh: float
    planned_kwh: Optional[float] = None
    feasible: Optional[bool] = None  # the planned energy reaches the target before the deadline
    max_power_kw: Optional[float] = None
    periods: List[DayAheadPeriodResponse]

class StrategyCostMonth(BaseModel):
    year: int
    month: int  # 1 is January, Dutch local time
    month_name: str
    energy_kwh: float
    normaal_dal_cost: float  # what the energy costs with the normaal and dal tariffs, including energy tax and VAT
    day_ahead_cost: float  # what it costs with the day-ahead market price plus markup, energy tax and VAT
    billed_cost: float  # what the charge reports show: each day by the strategy that was in force then
    billed_strategy: Optional[str] = None  # "normaal_dal", "day_ahead_15min" or "mixed"; null without energy
    day_ahead_coverage: float  # 0 to 1: the share of the energy with a stored market price (the rest is priced with the tariff)

class StrategyCostsResponse(BaseModel):
    current_strategy: str  # in force today: "normaal_dal" or "day_ahead_15min"
    charges_from: Optional[date] = None  # the day of the first charge
    day_ahead_prices_from: Optional[date] = None  # the first and the last day with a stored market price
    day_ahead_prices_until: Optional[date] = None
    months: List[StrategyCostMonth]  # the past twelve months, oldest first, from the first month with energy until this month

class UsageMonth(BaseModel):
    year: int
    month: int
    month_name: str
    total_kwh: float  # all charges at the chargers, of every resident
    my_kwh: float  # the charges with the cards of the signed-in resident
    my_cost: float  # the cost of those, as billed
    my_normaal_dal_cost: float  # what those would cost with the normaal and dal tariffs
    my_day_ahead_cost: float  # and with the day-ahead market price plus markup, energy tax and VAT

class UsageResponse(BaseModel):
    current_strategy: str  # in force today: "normaal_dal" or "day_ahead_15min"
    months: List[UsageMonth]  # the past twelve months, oldest first, from the first month with energy until this month
