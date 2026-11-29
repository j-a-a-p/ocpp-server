from pydantic import BaseModel, Field, field_validator, model_validator
from datetime import datetime, date
from typing import Optional, List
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

class PowerLogAnalyticsResponse(BaseModel):
    current_year_summary: PowerLogPeriodSummary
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

class ChargeTransactionResponse(ChargeTransactionBase):
    id: int
    created: datetime
    final_energy_kwh: Optional[float] = None
    power_logs: List[PowerLogResponse] = []
    card_name: Optional[str] = None

    class Config:
        from_attributes = True

class ChargingCostBase(BaseModel):
    kwh_price: float
    start_date: date

class ChargingCostResponse(BaseModel):
    id: int
    kwh_price: float  # tariff "normaal"
    kwh_price_dal: Optional[float] = None  # tariff "dal": weekend and 21:00-07:00
    end_date: Optional[date] = None
    created: datetime

    class Config:
        from_attributes = True

class ActiveChargingCostResponse(ChargingCostResponse):
    current_tariff: str  # "normaal" or "dal", the one that applies right now
    current_kwh_price: float  # the price that applies right now

class ChargingCostCreate(BaseModel):
    kwh_price: float  # tariff "normaal"
    kwh_price_dal: Optional[float] = None  # tariff "dal"; the same as normaal when left out
    start_date: date

class ChargingProfileBase(BaseModel):
    name: str
    profile_type: str
    status: str
    max_current: Optional[float] = None

class ChargingProfileResponse(ChargingProfileBase):
    id: int
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True

class ChargingProfileCreate(BaseModel):
    name: str
    profile_type: str
    max_current: Optional[float] = None

class ChargingProfileUpdate(BaseModel):
    name: Optional[str] = None
    profile_type: Optional[str] = None
    status: Optional[str] = None
    max_current: Optional[float] = None