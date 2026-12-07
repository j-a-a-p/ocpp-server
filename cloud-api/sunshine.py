"""How strong the sun is at the location of the chargers, for the sunshine charging profile.

Open-Meteo (https://open-meteo.com) is an open weather API that needs no account or key. Its forecast gives the
average shortwave radiation of every hour, in W/m²: the power of the sunlight on a horizontal surface, clouds
included. It is weakest at night and in the early morning and evening, and on a clear day it is at its strongest
around noon.

A value is about the hour *before* its timestamp (the 20:00 value of a June day is the sun between 19:00 and
20:00), so the stored starts_at is the timestamp minus one hour.

The table sunshine_hours always holds the latest forecast: every retrieval replaces it. The station controller
reads it and turns the sun's power into a charging limit. That is the station controller's work, not this module's.
"""
import asyncio
import logging
from datetime import datetime, timedelta, timezone

import requests
from sqlalchemy import func
from sqlalchemy.orm import Session

from database import SessionLocal
from models import Settings, SunshineHour

logger = logging.getLogger(__name__)

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
FORECAST_DAYS = 3  # from the start of today (UTC), so the next 24 hours are always covered
REQUEST_TIMEOUT_SECONDS = 30
HOUR = timedelta(hours=1)
REFRESH_EVERY = timedelta(hours=3)  # forecasts change, so they are fetched again
CHECK_EVERY = timedelta(minutes=15)  # the background loop looks if a retrieval is due, also after a failure


def fetch_sunshine(latitude: float, longitude: float) -> list[tuple[datetime, float]]:
    """(UTC start of the hour, average shortwave radiation of that hour in W/m²) for today and the days after it."""
    response = requests.get(
        OPEN_METEO_URL,
        params={
            "latitude": latitude,
            "longitude": longitude,
            "hourly": "shortwave_radiation",
            "forecast_days": FORECAST_DAYS,
            "timezone": "UTC",
            "timeformat": "unixtime",
        },
        timeout=REQUEST_TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    hourly = response.json()["hourly"]

    stamps, watts = hourly["time"], hourly["shortwave_radiation"]
    if len(stamps) != len(watts):
        raise ValueError("The sunshine hours and their times do not match")

    hours = []
    for stamp, value in zip(stamps, watts):
        if value is None:
            continue
        ends_at = datetime.fromtimestamp(stamp, tz=timezone.utc).replace(tzinfo=None)
        hours.append((ends_at - HOUR, max(float(value), 0.0)))
    return hours


def location_of(db: Session) -> tuple[float, float] | None:
    """(latitude, longitude) from the settings, None until management has set the location."""
    settings = db.get(Settings, 1)
    if settings is None or settings.latitude is None or settings.longitude is None:
        return None
    return settings.latitude, settings.longitude


def replace_sunshine(db: Session, hours: list[tuple[datetime, float]]) -> None:
    """The table holds exactly these hours afterwards."""
    db.query(SunshineHour).delete()
    db.add_all(SunshineHour(starts_at=starts_at, irradiance_w_m2=watts) for starts_at, watts in hours)
    db.commit()


def clear_sunshine(db: Session) -> None:
    replace_sunshine(db, [])


def retrieve() -> int:
    """Fetches the forecast for the location of the settings and stores it. Returns how many hours were stored.

    Without a location nothing is fetched and the stored hours are removed."""
    with SessionLocal() as db:
        location = location_of(db)
        if location is None:
            clear_sunshine(db)
            return 0
    hours = fetch_sunshine(*location)
    with SessionLocal() as db:
        # The location may have been changed while the forecast was on its way. Then it is not the forecast of
        # the place that is set now, and the next retrieval fetches the right one.
        if location_of(db) != location:
            return 0
        replace_sunshine(db, hours)
    logger.info(f"Sunshine forecast for {location[0]}, {location[1]}: {len(hours)} hours stored")
    return len(hours)


def retrieve_in_background() -> None:
    """For a background task: errors are logged, the loop tries again later."""
    try:
        retrieve()
    except Exception:
        logger.exception("Sunshine retrieval failed")


def is_due(now: datetime) -> bool:
    """True when there is no forecast for the current hour, or the forecast is older than REFRESH_EVERY.

    `now` is UTC without timezone, like the tables."""
    with SessionLocal() as db:
        if location_of(db) is None:
            # Nothing to fetch. retrieve() empties the table, which is also due when it still holds old hours.
            return db.query(SunshineHour).count() > 0
        current_hour = now.replace(minute=0, second=0, microsecond=0)
        has_current_hour = db.query(SunshineHour).filter(SunshineHour.starts_at == current_hour).count() > 0
        fetched_at = db.query(func.min(SunshineHour.fetched_at)).scalar()
    return not has_current_hour or fetched_at is None or now - fetched_at >= REFRESH_EVERY


async def run_sunshine_retrieval() -> None:
    """Runs for as long as the cloud API runs. Errors are logged; a retrieval that failed is tried again at the
    next check, because it is still due."""
    while True:
        try:
            if await asyncio.to_thread(is_due, datetime.utcnow()):
                await asyncio.to_thread(retrieve)
        except Exception:
            logger.exception("Sunshine retrieval failed")
        await asyncio.sleep(CHECK_EVERY.total_seconds())
