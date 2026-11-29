"""The day-ahead planner: cheapest 15-minute periods first, each at its own power."""
from datetime import datetime, timedelta

import pytest

from price_optimizer import PricedPeriod, plan_charging

START = datetime(2026, 11, 29, 0, 0)


def periods(*prices: float) -> list[PricedPeriod]:
    return [PricedPeriod(START + timedelta(minutes=15 * index), price) for index, price in enumerate(prices)]


def power_by_period(plan) -> list[float]:
    return [round(period.power_kw, 6) for period in plan.periods]


class TestPlanning:
    def test_the_cheapest_periods_are_filled_first(self):
        plan = plan_charging(periods(0.30, 0.10, 0.20, 0.40), target_kwh=2, max_power_kw=4)

        assert power_by_period(plan) == [0, 4, 4, 0]

    def test_the_marginal_period_runs_at_partial_power_so_the_target_is_met_exactly(self):
        plan = plan_charging(periods(0.10, 0.20, 0.30), target_kwh=1.5, max_power_kw=4)

        assert power_by_period(plan) == [4, 2, 0]
        assert plan.planned_kwh == pytest.approx(1.5)
        assert plan.feasible

    def test_periods_do_not_have_to_be_next_to_each_other(self):
        plan = plan_charging(periods(0.10, 0.50, 0.12, 0.50), target_kwh=2, max_power_kw=4)

        assert power_by_period(plan) == [4, 0, 4, 0]

    def test_no_period_gets_more_than_the_maximum_power(self):
        plan = plan_charging(periods(*[0.1 + index * 0.01 for index in range(96)]), target_kwh=50, max_power_kw=7.4)

        assert max(period.power_kw for period in plan.periods) == pytest.approx(7.4)
        assert all(period.power_kw <= 7.4 + 1e-9 for period in plan.periods)

    def test_the_energy_of_a_period_is_its_power_for_fifteen_minutes(self):
        plan = plan_charging(periods(0.10), target_kwh=0.5, max_power_kw=7.4)

        assert plan.periods[0].energy_kwh == pytest.approx(0.5)
        assert plan.periods[0].power_kw == pytest.approx(2.0)

    def test_a_target_that_no_period_can_reach_is_not_feasible(self):
        plan = plan_charging(periods(0.10, 0.20), target_kwh=10, max_power_kw=4)

        assert not plan.feasible
        assert plan.planned_kwh == pytest.approx(2)

    def test_no_periods_is_not_feasible_when_energy_is_needed(self):
        plan = plan_charging([], target_kwh=5, max_power_kw=7.4)

        assert plan.periods == []
        assert not plan.feasible

    def test_no_energy_needed_charges_nothing(self):
        plan = plan_charging(periods(0.10, 0.20), target_kwh=0, max_power_kw=7.4)

        assert power_by_period(plan) == [0, 0]
        assert plan.feasible

    def test_equal_prices_go_to_the_earlier_period(self):
        plan = plan_charging(periods(0.20, 0.20, 0.20), target_kwh=1, max_power_kw=4)

        assert power_by_period(plan) == [4, 0, 0]

    def test_the_plan_is_in_time_order(self):
        plan = plan_charging(periods(0.30, 0.10, 0.20), target_kwh=1, max_power_kw=4)

        assert [period.starts_at for period in plan.periods] == [START, START + timedelta(minutes=15), START + timedelta(minutes=30)]

    def test_a_negative_target_is_refused(self):
        with pytest.raises(ValueError):
            plan_charging(periods(0.10), target_kwh=-1, max_power_kw=7.4)
