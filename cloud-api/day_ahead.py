"""The day-ahead market prices of the Dutch bidding zone, stored in 15-minute periods.

Energy-Charts publishes the day-ahead prices of the market as soon as they are known, around 12:45 for the next day.
This module fetches them, stores the periods that are not stored yet, and keeps the store up to date with a daily
retrieval that runs in the background of the cloud API.

The table day_ahead_prices is the precise log of the market prices as published, in EUR/MWh. A stored period is never
changed. The markup, energy tax and VAT are not stored with it: they are added when the price is read.

The history is filled in too: the days since the first charge that have no (complete) prices are retrieved, so every
charge can be compared with the market price of its time. The market priced per hour until 2025-10-01; an hourly price
is stored as the price of each of the four periods in that hour.
"""
import asyncio
import logging
from collections import Counter
from datetime import date, datetime, time, timedelta, timezone
from time import sleep

import requests
from sqlalchemy import func
from sqlalchemy.orm import Session

from database import SessionLocal
from models import DayAheadPrice, PowerLog
from tariff import LOCAL_TIMEZONE, to_local

logger = logging.getLogger(__name__)

ENERGY_CHARTS_PRICE_URL = "https://api.energy-charts.info/price"
BIDDING_ZONE = "NL"
EXPECTED_UNIT = "EUR / MWh"
PERIOD = timedelta(minutes=15)
PUBLISHED_AT = time(14, 0)  # local time: tomorrow's prices are fetched from here on, once a day
RETRY_EVERY = timedelta(minutes=30)  # while tomorrow's prices are still missing
REQUEST_TIMEOUT_SECONDS = 30
BACKFILL_CHUNK_DAYS = 31  # days per request when the history is retrieved
BACKFILL_PAUSE_SECONDS = 3  # between two requests of the history
RATE_LIMIT_WAIT_SECONDS = 30  # after a refusal for asking too often; times the number of the attempt
RATE_LIMIT_RETRIES = 4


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

    periods = []
    for index, (stamp, price) in enumerate(zip(stamps, prices)):
        if price is None:
            continue
        starts_at = datetime.fromtimestamp(stamp, tz=timezone.utc).replace(tzinfo=None)
        # The market priced per hour until 2025-10-01 and per 15 minutes since. An hourly price is the price of each
        # of the four periods in that hour, so a day is always complete with 92, 96 or 100 periods.
        for part in range(_periods_in_step(stamps, index)):
            periods.append((starts_at + part * PERIOD, float(price)))
    return periods


def _periods_in_step(stamps: list[int], index: int) -> int:
    """How many 15 minute periods the price at stamps[index] covers: the time until the next price, or the time
    since the one before it for the last price."""
    if index + 1 < len(stamps):
        step = stamps[index + 1] - stamps[index]
    elif index > 0:
        step = stamps[index] - stamps[index - 1]
    else:
        step = PERIOD.total_seconds()
    return max(1, int(step // PERIOD.total_seconds()))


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


def first_charge_day(db: Session) -> date | None:
    """The local day of the oldest power log: the day the charge statistics start. None without any charge."""
    first = db.query(func.min(PowerLog.created)).scalar()
    return to_local(first).date() if first else None


def days_without_prices(db: Session, first_day: date, last_day: date) -> list[date]:
    """The local days from first_day to last_day (both included) that do not have all their periods stored."""
    start, _ = local_day_bounds_utc(first_day)
    _, end = local_day_bounds_utc(last_day)
    stored = Counter(
        to_local(row[0]).date()
        for row in db.query(DayAheadPrice.starts_at).filter(DayAheadPrice.starts_at >= start, DayAheadPrice.starts_at < end)
    )
    days = (first_day + timedelta(days=offset) for offset in range((last_day - first_day).days + 1))
    return [day for day in days if stored[day] < periods_in_local_day(day)]


def day_ranges(days: list[date], max_days: int = BACKFILL_CHUNK_DAYS) -> list[tuple[date, date]]:
    """Groups days (in order) into ranges of consecutive days of at most max_days, one retrieval each."""
    ranges: list[tuple[date, date]] = []
    for day in days:
        if ranges and day - ranges[-1][1] == timedelta(days=1) and (day - ranges[-1][0]).days < max_days:
            ranges[-1] = (ranges[-1][0], day)
        else:
            ranges.append((day, day))
    return ranges


def backfill_history(today: date) -> int:
    """Retrieves the day-ahead prices of the days since the first charge that are not stored yet, so that every
    charge can be compared with the market price of its time. Returns how many periods were added.

    Energy-Charts limits how often it can be called, so the ranges are retrieved with a pause in between, and a
    refusal for asking too often is waited out. A range that fails is logged and skipped; the next backfill tries it
    again."""
    with SessionLocal() as db:
        first_day = first_charge_day(db)
        missing = days_without_prices(db, first_day, today) if first_day and first_day <= today else []
    added = 0
    for index, (first, last) in enumerate(day_ranges(missing)):
        if index:
            sleep(BACKFILL_PAUSE_SECONDS)
        try:
            added += retrieve_patiently(first, last)
        except requests.HTTPError as error:
            if error.response is not None and error.response.status_code == 404:
                # Energy-Charts answers 404 for days it has no prices of (a gap in what the market published).
                logger.warning(f"Day-ahead prices {first} to {last} are not published")
            else:
                logger.exception(f"Day-ahead prices {first} to {last} could not be retrieved")
        except Exception:
            logger.exception(f"Day-ahead prices {first} to {last} could not be retrieved")
    return added


def retrieve_patiently(first_day: date, last_day: date) -> int:
    """Like retrieve, but waits and tries again when Energy-Charts says that it is asked too often."""
    for attempt in range(RATE_LIMIT_RETRIES + 1):
        try:
            return retrieve(first_day, last_day)
        except requests.HTTPError as error:
            if error.response is None or error.response.status_code != 429 or attempt == RATE_LIMIT_RETRIES:
                raise
            wait = RATE_LIMIT_WAIT_SECONDS * (attempt + 1)
            logger.warning(f"Energy-Charts is asked too often, trying again in {wait} seconds")
            sleep(wait)
    raise AssertionError("unreachable")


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
    """Runs for as long as the cloud API runs. Errors are logged; the next attempt comes as planned.

    Once a day (and at startup) the prices of the days since the first charge that were never stored are retrieved."""
    backfilled_on = None
    while True:
        try:
            await asyncio.to_thread(retrieve_missing_prices, datetime.now(LOCAL_TIMEZONE))
        except Exception:
            logger.exception("Day-ahead price retrieval failed")

        today = datetime.now(LOCAL_TIMEZONE).date()
        if backfilled_on != today:
            try:
                await asyncio.to_thread(backfill_history, today)
            except Exception:
                logger.exception("Day-ahead price backfill failed")
            backfilled_on = today

        now = datetime.now(LOCAL_TIMEZONE)
        try:
            tomorrow_complete = await asyncio.to_thread(is_complete, now.date() + timedelta(days=1))
        except Exception:
            logger.exception("Could not check the stored day-ahead prices")
            tomorrow_complete = False
        wait = (next_check_at(now, tomorrow_complete) - now).total_seconds()
        await asyncio.sleep(max(wait, 1))
