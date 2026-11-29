"""Plans the charging power of the day-ahead price, one 15-minute period at a time.

Every period has its own all-in price and its own power limit, so nothing is averaged over an hour and no
charging block is assumed. The energy target is filled cheapest period first, each period up to the maximum
power. The last period that is needed runs at partial power, so the target is met exactly, not rounded up.
This module does no database or network work; it only computes.
"""
from dataclasses import dataclass
from datetime import datetime

PERIOD_HOURS = 0.25  # the market prices per 15 minutes


@dataclass(frozen=True)
class PricedPeriod:
    starts_at: datetime  # UTC
    price_eur_kwh: float  # the total price of the period, including energy tax and VAT


@dataclass(frozen=True)
class PlannedPeriod:
    starts_at: datetime
    price_eur_kwh: float
    power_kw: float
    energy_kwh: float


@dataclass(frozen=True)
class Plan:
    periods: list[PlannedPeriod]  # every period given, in time order; power is 0 where nothing is charged
    target_kwh: float
    planned_kwh: float

    @property
    def feasible(self) -> bool:
        """True when the planned energy reaches the target before the deadline."""
        return self.planned_kwh + 1e-9 >= self.target_kwh


def plan_charging(periods: list[PricedPeriod], target_kwh: float, max_power_kw: float) -> Plan:
    """Fills the cheapest periods first. Each period gets the power that delivers its share of the energy.

    Ties in price go to the earlier period. Periods are not required to be consecutive.
    """
    if target_kwh < 0:
        raise ValueError("The energy target cannot be negative")
    if max_power_kw < 0:
        raise ValueError("The maximum power cannot be negative")

    energy_by_start = {}
    remaining = target_kwh
    cheapest_first = sorted(periods, key=lambda period: (period.price_eur_kwh, period.starts_at))
    for period in cheapest_first:
        if remaining <= 1e-9:
            break
        energy = min(max_power_kw * PERIOD_HOURS, remaining)
        energy_by_start[period.starts_at] = energy
        remaining -= energy

    planned = [
        PlannedPeriod(
            starts_at=period.starts_at,
            price_eur_kwh=period.price_eur_kwh,
            power_kw=energy_by_start.get(period.starts_at, 0.0) / PERIOD_HOURS,
            energy_kwh=energy_by_start.get(period.starts_at, 0.0),
        )
        for period in sorted(periods, key=lambda period: period.starts_at)
    ]
    planned_kwh = sum(period.energy_kwh for period in planned)
    return Plan(periods=planned, target_kwh=target_kwh, planned_kwh=planned_kwh)
