from sqlalchemy import Boolean, Column, Date, Integer, String, ForeignKey, DateTime, Enum, Float, literal
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from database import Base
from datetime import datetime
import enum

class ResidentStatus(enum.Enum):
    INVITED = "invited"
    ACTIVE = "active"

class Household(Base):
    __tablename__ = "households"

    id = Column(Integer, primary_key=True, index=True)
    start_date = Column(Date, nullable=True)
    end_date = Column(Date, nullable=True)

    members = relationship("Resident", back_populates="household")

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
    # Comma separated role names, written by the cloud API. Only accounts with the "resident" role may charge.
    roles = Column(String, nullable=False, default="", server_default="")
    household_id = Column(Integer, ForeignKey("households.id"), nullable=True)
    # The profile the resident picked. NULL means the default profile. The cloud API writes it.
    charging_profile_id = Column(Integer, ForeignKey("charging_profiles.id", ondelete="SET NULL"), nullable=True)

    household = relationship("Household", back_populates="members")
    cards = relationship("Card", back_populates="resident")

    @classmethod
    def has_role_sql(cls, role: str):
        """SQL condition: the account has this role. Matches whole role names, not parts of them."""
        return (literal(",") + cls.roles + literal(",")).like(f"%,{role},%")

class Card(Base):
    __tablename__ = "cards"

    #TODO at some point you want to add a tenant id to this key
    rfid = Column(String, primary_key=True, index=True)  # Using RFID as primary key
    resident_id = Column(Integer, ForeignKey("residents.id", ondelete="RESTRICT"))
    # A manager can switch a card off: it stays registered but cannot start a charge.
    enabled = Column(Boolean, nullable=False, default=True, server_default="1")
    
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

class ChargeTransactionProfile(Base):
    """A charging profile that a charge ran on: the controller adds a row when it sends the profile to the charger.
    The first row of a charge is the starting profile."""
    __tablename__ = "charge_transaction_profiles"

    id = Column(Integer, primary_key=True)
    charge_transaction_id = Column(Integer, ForeignKey("charge_transactions.id", ondelete="CASCADE"), nullable=False)
    charging_profile_id = Column(Integer, ForeignKey("charging_profiles.id", ondelete="RESTRICT"), nullable=False)
    started_at = Column(DateTime, nullable=False, server_default=func.now())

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
    """One WebSocket connection of a charging station, for the stations page of the management portal."""
    __tablename__ = "station_connections"

    id = Column(Integer, primary_key=True, index=True)
    station_id = Column(String, nullable=False)
    connected_at = Column(DateTime, nullable=False, server_default=func.now())
    last_seen_at = Column(DateTime, nullable=False, server_default=func.now())
    disconnected_at = Column(DateTime, nullable=True)

class ProfileStatus(enum.Enum):
    DRAFT = "Draft"
    ACTIVE = "Active"
    INACTIVE = "Inactive"

class ProfileType(enum.Enum):
    MAX_CURRENT = "max_current"
    POWER_SCHEDULE = "power_schedule"
    SUNSHINE = "sunshine"

class SunshineHour(Base):
    """How strong the sun is in one hour, in W/m². Written by the cloud API."""
    __tablename__ = "sunshine_hours"

    id = Column(Integer, primary_key=True)
    starts_at = Column(DateTime, nullable=False, unique=True)  # UTC start of the hour
    irradiance_w_m2 = Column(Float, nullable=False)

class ChargingProfilePeriod(Base):
    """One slice of a daily power schedule: the limit holds from start_minute until the next slice."""
    __tablename__ = "charging_profile_periods"

    id = Column(Integer, primary_key=True)
    profile_id = Column(Integer, ForeignKey("charging_profiles.id", ondelete="CASCADE"), nullable=False)
    start_minute = Column(Integer, nullable=False)
    limit_kw = Column(Float, nullable=False)

    profile = relationship("ChargingProfile", back_populates="periods")

class ChargingProfile(Base):
    """A charging profile. The station controller reads the daily power schedule when a charge starts."""
    __tablename__ = "charging_profiles"

    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)
    profile_type = Column(Enum(ProfileType), nullable=False)
    status = Column(Enum(ProfileStatus))
    is_default = Column(Boolean, nullable=False, default=False)
    periods = relationship(
        "ChargingProfilePeriod",
        back_populates="profile",
        order_by=ChargingProfilePeriod.start_minute,
    )

class StationMaxPower(Base):
    """The maximum charging power of a station in kW. Written when the station connects."""
    __tablename__ = "station_max_power"

    station_id = Column(String, primary_key=True)
    max_power_kw = Column(Float, nullable=False)
    reported_at = Column(DateTime, nullable=False, server_default=func.now())