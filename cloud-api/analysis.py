"""The analysis of the charged energy of the past twelve months, month by month: what it cost per pricing strategy
and who used it.

Everything is calculated from the real measurements (power logs), like the charge reports: a log counts for the
increase of the meter since the previous log of the same charge (see crud.energy_steps). A step belongs to the month of
its measurement in Dutch local time, and is priced at the moment of its measurement.

Cost per strategy, for the same energy:
    normaal_dal      the normaal or dal tariff of the time of day
    day_ahead_15min  the market price of the 15 minute period plus the markup, energy tax and VAT of the energy price
                     settings of that period. A period without a stored market price is priced with the tariff, like the
                     charge reports do, and is left out of day_ahead_coverage.
    billed           what the charge reports show: each day by the strategy that was in force on that day.
"""
from collections import defaultdict
from datetime import datetime
from itertools import groupby
from typing import Iterable, Iterator, Optional

from sqlalchemy.orm import Session

from crud import PriceLookup, energy_steps, strategy_in_use
from models import ChargeTransaction, PowerLog
from power_log_analytics import MONTH_NAMES
from tariff import LOCAL_TIMEZONE

MIXED = "mixed"  # the billed strategy of a month in which the strategy was switched
WINDOW_MONTHS = 12  # the past twelve calendar months, the current month included


class _LogRow:
    """What energy_steps needs of a power log."""

    __slots__ = ("created", "energy_kwh")

    def __init__(self, created: datetime, energy_kwh: float):
        self.created = created
        self.energy_kwh = energy_kwh


def charged_steps(db: Session) -> Iterator[tuple[str, datetime, float]]:
    """(rfid of the card, local time, kWh) for every step of every charge with energy, in the order of the charges."""
    rows = (
        db.query(PowerLog.charge_transaction_id, PowerLog.created, PowerLog.energy_kwh, ChargeTransaction.rfid)
        .join(ChargeTransaction, PowerLog.charge_transaction_id == ChargeTransaction.id)
        .order_by(PowerLog.charge_transaction_id, PowerLog.created, PowerLog.id)
    )
    for _, charge in groupby(rows, key=lambda row: row.charge_transaction_id):
        logs = list(charge)
        for _, local, kwh in energy_steps([_LogRow(log.created, log.energy_kwh) for log in logs]):
            if kwh > 0:
                yield logs[0].rfid, local, kwh


def month_name(month: int) -> str:
    return MONTH_NAMES[month - 1]


def months_between(first: tuple[int, int], last: tuple[int, int]) -> list[tuple[int, int]]:
    """(year, month) from first to last, both included."""
    months = []
    year, month = first
    while (year, month) <= last:
        months.append((year, month))
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return months


def local_now() -> datetime:
    return datetime.now(LOCAL_TIMEZONE)


def window_start(now: datetime) -> tuple[int, int]:
    """The first of the WINDOW_MONTHS calendar months that end with the current month."""
    index = now.year * 12 + now.month - 1 - (WINDOW_MONTHS - 1)
    return index // 12, index % 12 + 1


def _window_months(months: Iterable[tuple[int, int]], now: datetime) -> list[tuple[int, int]]:
    """The months of the window from the first one with energy until the current month, so a month without charges
    in between shows as zero. Empty when nothing was charged in the window."""
    start = window_start(now)
    known = sorted(month for month in months if month >= start)
    if not known:
        return []
    return months_between(known[0], (now.year, now.month))


class _StrategyMonth:
    def __init__(self):
        self.kwh = 0.0
        self.market_kwh = 0.0
        self.normaal_dal_cost = 0.0
        self.day_ahead_cost = 0.0
        self.billed_cost = 0.0
        self.billed_strategies: set[str] = set()

    def add(self, prices: PriceLookup, local: datetime, kwh: float) -> None:
        """Prices the energy of one step with every strategy, and as billed."""
        tariff_rate = prices.tariff_rate_at(local)
        market_rate = prices.day_ahead_rate_at(local)
        self.kwh += kwh
        self.normaal_dal_cost += kwh * tariff_rate
        self.day_ahead_cost += kwh * (market_rate if market_rate is not None else tariff_rate)
        if market_rate is not None:
            self.market_kwh += kwh
        self.billed_strategies.add(prices.strategy_on(local.date()))
        self.billed_cost += kwh * prices.rate_at(local)


def strategy_costs(db: Session, now: Optional[datetime] = None) -> dict:
    """The energy and the cost of each month of the past twelve months by each pricing strategy, oldest month first."""
    now = (now or local_now()).astimezone(LOCAL_TIMEZONE)
    start = window_start(now)
    prices = PriceLookup(db)
    months: dict[tuple[int, int], _StrategyMonth] = defaultdict(_StrategyMonth)

    for _, local, kwh in charged_steps(db):
        key = (local.year, local.month)
        if key >= start:
            months[key].add(prices, local, kwh)

    result = []
    for year, number in _window_months(months, now):
        month = months.get((year, number)) or _StrategyMonth()
        result.append({
            "year": year,
            "month": number,
            "month_name": month_name(number),
            "energy_kwh": month.kwh,
            "normaal_dal_cost": month.normaal_dal_cost,
            "day_ahead_cost": month.day_ahead_cost,
            "billed_cost": month.billed_cost,
            "billed_strategy": _billed_strategy(month.billed_strategies),
            "day_ahead_coverage": month.market_kwh / month.kwh if month.kwh else 1.0,
        })
    return {"current_strategy": strategy_in_use(db), "months": result}


def _billed_strategy(strategies: set[str]) -> Optional[str]:
    if not strategies:
        return None
    return next(iter(strategies)) if len(strategies) == 1 else MIXED


def usage_per_month(db: Session, rfids: set[str], now: Optional[datetime] = None) -> list[dict]:
    """For each month of the past twelve months the energy of all charges, and the energy and cost of the charges with
    the given cards: as billed and by each pricing strategy. Oldest month first. Only the total of all charges says
    something about the others: nobody else's usage can be told from it."""
    now = (now or local_now()).astimezone(LOCAL_TIMEZONE)
    start = window_start(now)
    prices = PriceLookup(db)
    total_kwh: dict[tuple[int, int], float] = defaultdict(float)
    mine: dict[tuple[int, int], _StrategyMonth] = defaultdict(_StrategyMonth)

    for rfid, local, kwh in charged_steps(db):
        key = (local.year, local.month)
        if key < start:
            continue
        total_kwh[key] += kwh
        if rfid in rfids:
            mine[key].add(prices, local, kwh)

    result = []
    for year, number in _window_months(total_kwh, now):
        month = mine.get((year, number)) or _StrategyMonth()
        result.append({
            "year": year, "month": number, "month_name": month_name(number),
            "total_kwh": total_kwh.get((year, number), 0.0),
            "my_kwh": month.kwh,
            "my_cost": month.billed_cost,
            "my_normaal_dal_cost": month.normaal_dal_cost,
            "my_day_ahead_cost": month.day_ahead_cost,
        })
    return result
