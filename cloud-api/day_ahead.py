"""The day-ahead market prices of the Dutch bidding zone, stored in 15-minute periods.

Energy-Charts publishes the day-ahead prices of the market as soon as they are known, around 12:45 for the next day.
This module fetches them, stores the periods that are not stored yet, and keeps the store up to date with a daily
retrieval that runs in the background of the cloud API.

The table day_ahead_prices is the precise log of the market prices as published, in EUR/MWh. A stored period is never
changed. The markup, energy tax and VAT are not stored with it: they are added when the price is read.
"""
import asyncio
import logging
from datetime import date, datetime, time, timedelta, timezone

import requests
from sqlalchemy.orm import Session

from database import SessionLocal
from models import DayAheadPrice
from tariff import LOCAL_TIMEZONE

logger = logging.getLogger(__name__)

ENERGY_CHARTS_PRICE_URL = "https://api.energy-charts.info/price"
BIDDING_ZONE = "NL"
EXPECTED_UNIT = "EUR / MWh"
PERIOD = timedelta(minutes=15)
PUBLISHED_AT = time(14, 0)  # local time: tomorrow's prices are fetched from here on, once a day
RETRY_EVERY = timedelta(minutes=30)  # while tomorrow's prices are still missing
REQUEST_TIMEOUT_SECONDS = 30


def local_day_bounds_utc(day: date) -> tuple[datetime, datetime]:
    """The UTC start (inclusive) and end (exclusive) of a day in the Netherlands, without timezone like the tables."""
    start = datetime.combine(day, time(0), tzinfo=LOCAL_TIMEZONE)
    end = datetime.combine(day + timedelta(days=1), time(0), tzinfo=LOCAL_TIMEZONE)
    return (
        start.astimezone(timezone.utc).replace(tzinfo=None),
        end.astimezone(timezone.utc).replace(tzinfo=None),
    )


def periods_in_local_day(day: date) -> int:
    """92, 96 or 100 periods: a day has 23 or 25 hours on the daylight saving changeover days."""
    start, end = local_day_bounds_utc(day)
    return int((end - start) / PERIOD)


def quarter_hour_start(moment: datetime) -> datetime:
    """The start of the 15 minute period that contains the moment."""
    return moment.replace(minute=moment.minute // 15 * 15, second=0, microsecond=0)


def fetch_prices(first_day: date, last_day: date) -> list[tuple[datetime, float]]:
    """(UTC start of the period, price in EUR/MWh) for the days from first_day to last_day, both included."""
    response = requests.get(
        ENERGY_CHARTS_PRICE_URL,
        params={"bzn": BIDDING_ZONE, "start": first_day.isoformat(), "end": last_day.isoformat()},
        timeout=REQUEST_TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    data = response.json()
    if data.get("unit") != EXPECTED_UNIT:
        raise ValueError(f"Unexpected unit of the day-ahead prices: {data.get('unit')!r}")

    stamps, prices = data["unix_seconds"], data["price"]
    if len(stamps) != len(prices):
        raise ValueError("The day-ahead prices and their times do not match")
    return [
        (datetime.fromtimestamp(stamp, tz=timezone.utc).replace(tzinfo=None), float(price))
        for stamp, price in zip(stamps, prices)
        if price is not None
    ]


def store_prices(db: Session, prices: list[tuple[datetime, float]]) -> int:
    """Stores the periods that are not stored yet. A period that is stored already is left alone.

    Returns how many periods were added."""
    if not prices:
        return 0
    starts = [starts_at for starts_at, _ in prices]
    known = {row[0] for row in db.query(DayAheadPrice.starts_at).filter(DayAheadPrice.starts_at.in_(starts)).all()}
    added = 0
    for starts_at, price in prices:
        if starts_at in known:
            continue
        db.add(DayAheadPrice(starts_at=starts_at, price_eur_mwh=price))
        known.add(starts_at)
        added += 1
    db.commit()
    return added


def is_complete(day: date) -> bool:
    """True when every period of the day is stored."""
    start, end = local_day_bounds_utc(day)
    with SessionLocal() as db:
        stored = (
            db.query(DayAheadPrice)
            .filter(DayAheadPrice.starts_at >= start, DayAheadPrice.starts_at < end)
            .count()
        )
    return stored >= periods_in_local_day(day)


def retrieve(first_day: date, last_day: date) -> int:
    """Fetches the prices of the days and stores what is new. Returns how many periods were added."""
    prices = fetch_prices(first_day, last_day)
    with SessionLocal() as db:
        added = store_prices(db, prices)
    logger.info(f"Day-ahead prices {first_day} to {last_day}: {len(prices)} periods received, {added} stored")
    return added


def retrieve_missing_prices(now: datetime) -> None:
    """Fetches what is missing: today's prices if they were never stored (the service was down when they were
    published), and tomorrow's once they are published."""
    wanted = []
    today = now.date()
    if not is_complete(today):
        wanted.append(today)
    tomorrow = today + timedelta(days=1)
    if now.time() >= PUBLISHED_AT and not is_complete(tomorrow):
        wanted.append(tomorrow)
    if wanted:
        retrieve(min(wanted), max(wanted))


def next_check_at(now: datetime, tomorrow_complete: bool) -> datetime:
    """When the retrieval runs next, in local time: at PUBLISHED_AT, and every RETRY_EVERY while tomorrow's
    prices are still missing after that."""
    publication_today = datetime.combine(now.date(), PUBLISHED_AT, tzinfo=LOCAL_TIMEZONE)
    if now < publication_today:
        return publication_today
    if not tomorrow_complete:
        return now + RETRY_EVERY
    return datetime.combine(now.date() + timedelta(days=1), PUBLISHED_AT, tzinfo=LOCAL_TIMEZONE)


async def run_daily_retrieval() -> None:
    """Runs for as long as the cloud API runs. Errors are logged; the next attempt comes as planned."""
    while True:
        try:
            await asyncio.to_thread(retrieve_missing_prices, datetime.now(LOCAL_TIMEZONE))
        except Exception:
            logger.exception("Day-ahead price retrieval failed")

        now = datetime.now(LOCAL_TIMEZONE)
        try:
            tomorrow_complete = await asyncio.to_thread(is_complete, now.date() + timedelta(days=1))
        except Exception:
            logger.exception("Could not check the stored day-ahead prices")
            tomorrow_complete = False
        wait = (next_check_at(now, tomorrow_complete) - now).total_seconds()
        await asyncio.sleep(max(wait, 1))
