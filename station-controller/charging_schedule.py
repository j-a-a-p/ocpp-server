"""The charging profile a resident chose, as an OCPP transaction profile.

There are two kinds of profile:

- a daily schedule (standard, boost): limits at times of the day that repeat every day. The hours are local time in
  the Netherlands, so 16:00 stays 16:00 across daylight saving time. A period's start is seconds after local
  midnight, which is not always start_minute * 60: on the spring-forward day that hour does not exist, and on the
  fall-back day it happens twice.
- the sunshine profile: the charging power follows the strength of the sun. The forecast (sunshine_hours) gives the
  average sunlight of each hour in W/m². About 800 W/m² is a clear midday in the Netherlands, so around noon the
  charge is at the full power of the profile when the sky is clear, and a weaker hour charges less, in proportion.
  No sun means no charging. Without a forecast the charge follows the default profile instead.
"""
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from database import SessionLocal
from models import (
    Card, ChargeTransaction, ChargeTransactionProfile, ChargingProfile, ProfileStatus, ProfileType, SunshineHour,
)

LOCAL_TIMEZONE = ZoneInfo("Europe/Amsterdam")

SCHEDULE = "schedule"
SUNSHINE = "sunshine"

HOUR = timedelta(hours=1)
# About the strength of a clear midday sun in the Netherlands. At this much sun (and above it) the charge is at the
# full power of the profile, so around noon on a clear day the car charges at full power. A dimmer hour charges less.
FULL_SUN_W_M2 = 800


@dataclass(frozen=True)
class ChosenProfile:
    """What to send to the charger for one resident.

    periods are (start_minute, limit_kw). For a schedule that is the daily schedule. For the sunshine profile it is
    the one period whose limit is the power in full sun. sunny_hours are the (UTC start of the hour, W/m²) hours
    from the current hour on, only for the sunshine profile."""
    id: int
    kind: str
    periods: list[tuple[int, float]]
    sunny_hours: list[tuple[datetime, float]] = field(default_factory=list)


def _seconds_between(start: datetime, end: datetime) -> int:
    """Seconds from start to end.

    Two datetimes in the same zone subtract as wall-clock time, so the hour that daylight
    saving adds or removes would be missed. Comparing them in UTC counts that hour.
    """
    return int((end.astimezone(timezone.utc) - start.astimezone(timezone.utc)).total_seconds())


def _open() -> Session:
    return SessionLocal()


def _usable(profile: ChargingProfile | None) -> ChargingProfile | None:
    if profile is None or profile.status != ProfileStatus.ACTIVE or not profile.periods:
        return None
    return profile


def _utc_hour(moment: datetime | None) -> datetime:
    """The start of the hour of the moment, UTC without timezone like the tables."""
    now = moment or datetime.now(timezone.utc)
    if now.tzinfo is not None:
        now = now.astimezone(timezone.utc).replace(tzinfo=None)
    return now.replace(minute=0, second=0, microsecond=0)


def sunny_hours(db: Session, moment: datetime | None = None) -> list[tuple[datetime, float]]:
    """(UTC start of the hour, W/m²) for the hour of the moment and the hours after it.

    The list ends at the first hour that is not stored, so it is empty when the current hour is not known."""
    first = _utc_hour(moment)
    rows = (
        db.query(SunshineHour)
        .filter(SunshineHour.starts_at >= first)
        .order_by(SunshineHour.starts_at)
        .all()
    )
    hours = []
    for index, row in enumerate(rows):
        if row.starts_at != first + index * HOUR:
            break
        hours.append((row.starts_at, row.irradiance_w_m2))
    return hours


def power_for_sun(irradiance_w_m2: float, full_kw: float) -> float:
    """The charging power for this much sun.

    Full sun and anything stronger charge at full_kw. Below that the power is in proportion, and no sun charges
    nothing. 400 W/m² with a full power of 22 kW is 11 kW."""
    if full_kw <= 0 or irradiance_w_m2 <= 0:
        return 0.0
    return full_kw * min(irradiance_w_m2 / FULL_SUN_W_M2, 1.0)


def _chosen(profile: ChargingProfile, db: Session, moment: datetime | None) -> ChosenProfile | None:
    periods = [(period.start_minute, period.limit_kw) for period in profile.periods]
    if profile.profile_type != ProfileType.SUNSHINE:
        return ChosenProfile(id=profile.id, kind=SCHEDULE, periods=periods)
    hours = sunny_hours(db, moment)
    if not hours:
        return None
    return ChosenProfile(id=profile.id, kind=SUNSHINE, periods=periods, sunny_hours=hours)


def profile_for_rfid(rfid: str, moment: datetime | None = None) -> ChosenProfile | None:
    """The profile of the resident of this card: the one they chose, or the default one.

    The sunshine profile falls back to the default one while there is no sunshine forecast."""
    db = _open()
    try:
        card = db.query(Card).filter(Card.rfid == rfid.strip().upper()).first()
        if card is None or card.resident is None:
            return None
        if card.resident.charging_profile_id is not None:
            profile = _usable(db.get(ChargingProfile, card.resident.charging_profile_id))
            chosen = _chosen(profile, db, moment) if profile is not None else None
            if chosen is not None:
                return chosen
        default = _usable(db.query(ChargingProfile).filter(ChargingProfile.is_default.is_(True)).first())
        return _chosen(default, db, moment) if default is not None else None
    finally:
        db.close()


def profile_for_transaction(transaction_id: int, moment: datetime | None = None) -> ChosenProfile | None:
    """The profile of the resident who started this charge."""
    db = _open()
    try:
        transaction = db.get(ChargeTransaction, transaction_id)
        rfid = transaction.rfid if transaction is not None else None
    finally:
        db.close()
    if rfid is None:
        return None
    return profile_for_rfid(rfid, moment)


def record_profile(transaction_id: int, profile_id: int) -> bool:
    """Notes that the charge runs on this profile. Returns whether a row was added.

    Nothing is added when the charge already runs on the profile (the latest row names it), so the first row of a
    charge is its starting profile and every later row is a switch. The sunshine profile is sent again every hour with
    a new forecast, which is not a switch."""
    db = _open()
    try:
        latest = (
            db.query(ChargeTransactionProfile)
            .filter(ChargeTransactionProfile.charge_transaction_id == transaction_id)
            .order_by(ChargeTransactionProfile.id.desc())
            .first()
        )
        if latest is not None and latest.charging_profile_id == profile_id:
            return False
        if db.get(ChargeTransaction, transaction_id) is None:
            return False
        db.add(ChargeTransactionProfile(charge_transaction_id=transaction_id, charging_profile_id=profile_id))
        db.commit()
        return True
    finally:
        db.close()


def tx_profile(profile_id: int, transaction_id: int, periods: list[tuple[int, float]], moment: datetime | None = None) -> dict:
    """An OCPP 1.6 TxProfile that repeats these daily limits. Limits are watts."""
    now = moment or datetime.now(LOCAL_TIMEZONE)
    if now.tzinfo is None:
        now = now.replace(tzinfo=LOCAL_TIMEZONE)
    else:
        now = now.astimezone(LOCAL_TIMEZONE)
    midnight = datetime.combine(now.date(), time.min, tzinfo=LOCAL_TIMEZONE)
    next_midnight = datetime.combine(now.date() + timedelta(days=1), time.min, tzinfo=LOCAL_TIMEZONE)

    schedule_periods = []
    for start_minute, limit_kw in sorted(periods):
        at_clock = datetime.combine(
            now.date(), time(start_minute // 60, start_minute % 60), tzinfo=LOCAL_TIMEZONE,
        )
        schedule_periods.append({
            "startPeriod": _seconds_between(midnight, at_clock),
            "limit": limit_kw * 1000,
        })

    return {
        "chargingProfileId": profile_id,
        "transactionId": transaction_id,
        "stackLevel": 0,
        "chargingProfilePurpose": "TxProfile",
        "chargingProfileKind": "Recurring",
        "recurrencyKind": "Daily",
        "chargingSchedule": {
            "duration": _seconds_between(midnight, next_midnight),
            "startSchedule": midnight.isoformat(),
            "chargingRateUnit": "W",
            "chargingSchedulePeriod": schedule_periods,
        },
    }


def sunshine_tx_profile(profile_id: int, transaction_id: int, full_kw: float, hours: list[tuple[datetime, float]]) -> dict:
    """An OCPP 1.6 TxProfile whose limit of each hour follows the strength of the sun in that hour.

    The schedule starts at the beginning of the first hour and lasts as long as the forecast does. After that the
    charger has no limit from this profile, so it is sent again when the hour changes (see ChargePoint). Limits
    are whole watts."""
    start = hours[0][0].replace(tzinfo=timezone.utc)
    periods = []
    for index, (_, irradiance) in enumerate(hours):
        limit = int(round(power_for_sun(irradiance, full_kw) * 1000))
        # Neighbouring hours with the same limit are one period.
        if periods and periods[-1]["limit"] == limit:
            continue
        periods.append({"startPeriod": index * int(HOUR.total_seconds()), "limit": limit})

    return {
        "chargingProfileId": profile_id,
        "transactionId": transaction_id,
        "stackLevel": 0,
        "chargingProfilePurpose": "TxProfile",
        "chargingProfileKind": "Absolute",
        "chargingSchedule": {
            "duration": len(hours) * int(HOUR.total_seconds()),
            "startSchedule": start.isoformat(),
            "chargingRateUnit": "W",
            "chargingSchedulePeriod": periods,
        },
    }


def transaction_profile(chosen: ChosenProfile, transaction_id: int, moment: datetime | None = None) -> dict:
    """The TxProfile for this resident's charge."""
    if chosen.kind == SUNSHINE:
        sunny_kw = max((limit for _, limit in chosen.periods), default=0)
        return sunshine_tx_profile(chosen.id, transaction_id, sunny_kw, chosen.sunny_hours)
    return tx_profile(chosen.id, transaction_id, chosen.periods, moment)
