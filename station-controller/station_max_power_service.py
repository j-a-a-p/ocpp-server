import logging
from datetime import datetime, timezone

from database import SessionLocal
from models import StationMaxPower

# The power limit of a charger is in amps (charge_point.py). Voltage and phases turn amps into kW for the
# day-ahead planner. 230 volt and one phase is what the rest of the station controller assumes as well.
VOLTAGE = 230
PHASES = 1


def max_power_kw(max_current_amps: float) -> float:
    return max_current_amps * VOLTAGE * PHASES / 1000


def utc_now() -> datetime:
    """UTC without a timezone, the way every table stores its times."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class StationMaxPowerService:
    """Stores the maximum charging power of a station, for the cloud API. A problem is logged and ignored:
    the station must keep charging without it."""

    @staticmethod
    def report(station_id: str, power_kw: float) -> None:
        try:
            with SessionLocal() as db:
                stored = db.get(StationMaxPower, station_id)
                if stored is None:
                    db.add(StationMaxPower(station_id=station_id, max_power_kw=power_kw, reported_at=utc_now()))
                else:
                    stored.max_power_kw = power_kw
                    stored.reported_at = utc_now()
                db.commit()
        except Exception:
            logging.exception(f"Could not store the maximum power of station {station_id}")
