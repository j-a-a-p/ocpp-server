"""The cost of the energy follows the pricing strategy that is in force on the day of each measurement.

Normaal and dal days are priced with the tariff of the time of day. Day-ahead days are priced with the market price of
the 15 minute period of the measurement, plus the margin, energy tax and VAT of the energy price settings that applied
when the period started. A day starts at midnight Dutch time, so the switch happens at 23:00 UTC in winter and at
22:00 UTC in summer. The migrations start with 0.30 normaal and 0.29 dal.

Winter (UTC+1): Monday 2026-11-09 and Tuesday 2026-11-10. Summer (UTC+2): Monday 2026-06-01 and Tuesday 2026-06-02.
"""
from datetime import date, datetime, timedelta

import pytest

from crud import PriceLookup, calculate_power_log_costs, total_power_log_cost
from models import DayAheadPrice, EnergyPriceVersion, PowerLog
from pricing import all_in_price_eur_kwh
from tariff import to_local

NORMAAL_DAL = "normaal_dal"
DAY_AHEAD = "day_ahead_15min"
NORMAAL = 0.30
DAL = 0.29

SWITCH_DAY = date(2026, 11, 10)  # a Tuesday: day ahead from this day on
MONDAY_NOON = datetime(2026, 11, 9, 12, 0)  # 13:00 Dutch time: normaal
TUESDAY_NOON = datetime(2026, 11, 10, 12, 0)  # 13:00 Dutch time: normaal on the tariff, the market price on day ahead


def market(db, moment: datetime, eur_mwh: float) -> None:
    db.add(DayAheadPrice(starts_at=moment, price_eur_mwh=eur_mwh))
    db.commit()


def rate_at(db, utc: datetime) -> float:
    return PriceLookup(db).rate_at(to_local(utc))


def logs_at(*readings: tuple[datetime, float]) -> list[PowerLog]:
    """Power logs from (UTC moment, kWh on the meter)."""
    return [PowerLog(id=index + 1, created=created, power_kw=7.0, energy_kwh=energy) for index, (created, energy) in enumerate(readings)]


class TestWhichStrategyPricesAMoment:
    def test_the_tariff_is_used_until_the_day_of_the_switch(self, db, use_strategy):
        use_strategy(DAY_AHEAD, start=SWITCH_DAY)
        market(db, MONDAY_NOON, 100)

        # The day before the switch has a market price too, but it is a normaal and dal day.
        assert rate_at(db, MONDAY_NOON) == NORMAAL

    def test_the_market_price_is_used_from_the_day_of_the_switch(self, db, use_strategy):
        use_strategy(DAY_AHEAD, start=SWITCH_DAY)
        market(db, TUESDAY_NOON, 150)

        assert rate_at(db, TUESDAY_NOON) == pytest.approx(all_in_price_eur_kwh(150, 0, 0, 21))
        assert rate_at(db, TUESDAY_NOON) != NORMAAL

    def test_the_day_after_the_switch_is_still_day_ahead(self, db, use_strategy):
        use_strategy(DAY_AHEAD, start=SWITCH_DAY)
        wednesday = TUESDAY_NOON + timedelta(days=1)
        market(db, wednesday, 80)

        assert rate_at(db, wednesday) == pytest.approx(all_in_price_eur_kwh(80, 0, 0, 21))

    def test_the_switch_happens_at_midnight_dutch_time_in_winter(self, db, use_strategy):
        use_strategy(DAY_AHEAD, start=SWITCH_DAY)
        last_of_monday = datetime(2026, 11, 9, 22, 45)  # 23:45 Dutch time
        first_of_tuesday = datetime(2026, 11, 9, 23, 0)  # 00:00 Dutch time
        market(db, last_of_monday, 150)
        market(db, first_of_tuesday, 150)

        assert rate_at(db, last_of_monday) == DAL
        assert rate_at(db, first_of_tuesday) == pytest.approx(all_in_price_eur_kwh(150, 0, 0, 21))

    def test_the_switch_happens_at_midnight_dutch_time_in_summer(self, db, use_strategy):
        use_strategy(DAY_AHEAD, start=date(2026, 6, 2))
        last_of_monday = datetime(2026, 6, 1, 21, 45)  # 23:45 Dutch time
        first_of_tuesday = datetime(2026, 6, 1, 22, 0)  # 00:00 Dutch time
        market(db, last_of_monday, 150)
        market(db, first_of_tuesday, 150)

        assert rate_at(db, last_of_monday) == DAL
        assert rate_at(db, first_of_tuesday) == pytest.approx(all_in_price_eur_kwh(150, 0, 0, 21))

    def test_a_switch_back_to_normaal_and_dal_prices_the_later_days_with_the_tariff(self, db, use_strategy):
        use_strategy(DAY_AHEAD, start=date(2026, 11, 10))
        use_strategy(NORMAAL_DAL, start=date(2026, 11, 12))
        market(db, TUESDAY_NOON, 150)
        market(db, datetime(2026, 11, 12, 12, 0), 150)

        assert rate_at(db, TUESDAY_NOON) == pytest.approx(all_in_price_eur_kwh(150, 0, 0, 21))
        assert rate_at(db, datetime(2026, 11, 11, 12, 0)) == NORMAAL  # day ahead, but no price stored: the tariff
        assert rate_at(db, datetime(2026, 11, 12, 12, 0)) == NORMAAL  # normaal and dal again, the market price is ignored

    def test_a_scheduled_switch_that_has_not_started_does_not_matter_for_earlier_days(self, db, use_strategy):
        use_strategy(DAY_AHEAD, start=date(2999, 1, 1))
        market(db, TUESDAY_NOON, 150)

        assert rate_at(db, TUESDAY_NOON) == NORMAAL

    def test_without_a_switch_every_day_is_normaal_and_dal(self, db):
        market(db, TUESDAY_NOON, 150)

        assert rate_at(db, TUESDAY_NOON) == NORMAAL
        assert rate_at(db, datetime(2026, 11, 14, 12, 0)) == DAL  # Saturday


class TestTheDayAheadPrice:
    def test_every_15_minutes_have_their_own_price(self, db, use_strategy):
        use_strategy(DAY_AHEAD, start=SWITCH_DAY)
        market(db, TUESDAY_NOON, 100)
        market(db, TUESDAY_NOON + timedelta(minutes=15), 200)

        assert rate_at(db, TUESDAY_NOON) == pytest.approx(all_in_price_eur_kwh(100, 0, 0, 21))
        assert rate_at(db, TUESDAY_NOON + timedelta(minutes=14, seconds=59)) == pytest.approx(all_in_price_eur_kwh(100, 0, 0, 21))
        assert rate_at(db, TUESDAY_NOON + timedelta(minutes=15)) == pytest.approx(all_in_price_eur_kwh(200, 0, 0, 21))

    def test_the_margin_energy_tax_and_vat_are_added_to_the_market_price(self, db, use_strategy):
        use_strategy(DAY_AHEAD, start=SWITCH_DAY)
        db.add(EnergyPriceVersion(valid_from=datetime(2026, 11, 1), markup_eur_kwh=0.02, energy_tax_eur_kwh=0.10, vat_percent=9))
        db.commit()
        market(db, TUESDAY_NOON, 150)

        # (0.150 + 0.02 + 0.10) * 1.09
        assert rate_at(db, TUESDAY_NOON) == pytest.approx(0.2943)

    def test_a_period_gets_the_settings_that_applied_when_it_started(self, db, use_strategy):
        use_strategy(DAY_AHEAD, start=SWITCH_DAY)
        db.add(EnergyPriceVersion(valid_from=datetime(2026, 11, 1), markup_eur_kwh=0.02))
        db.add(EnergyPriceVersion(valid_from=TUESDAY_NOON + timedelta(minutes=15), markup_eur_kwh=0.05))
        db.commit()
        market(db, TUESDAY_NOON, 100)
        market(db, TUESDAY_NOON + timedelta(minutes=15), 100)

        assert rate_at(db, TUESDAY_NOON) == pytest.approx(all_in_price_eur_kwh(100, 0.02, 0, 21))
        assert rate_at(db, TUESDAY_NOON + timedelta(minutes=15)) == pytest.approx(all_in_price_eur_kwh(100, 0.05, 0, 21))

    def test_a_negative_market_price_is_a_lower_rate(self, db, use_strategy):
        use_strategy(DAY_AHEAD, start=SWITCH_DAY)
        market(db, TUESDAY_NOON, -50)

        assert rate_at(db, TUESDAY_NOON) == pytest.approx(-0.05 * 1.21)

    def test_a_period_without_a_stored_market_price_falls_back_to_the_tariff(self, db, use_strategy):
        use_strategy(DAY_AHEAD, start=SWITCH_DAY)
        market(db, TUESDAY_NOON + timedelta(minutes=15), 150)

        # The energy is not free because a price is missing.
        assert rate_at(db, TUESDAY_NOON) == NORMAAL
        assert rate_at(db, datetime(2026, 11, 10, 20, 0)) == DAL  # 21:00 Dutch time, the dal tariff

    def test_no_market_prices_are_read_while_the_tariff_is_in_use(self, db, monkeypatch):
        prices = PriceLookup(db)
        monkeypatch.setattr(db, "query", lambda *a, **k: pytest.fail("the market prices were read"))

        assert prices.rate_at(to_local(MONDAY_NOON)) == NORMAAL


class TestCostsOfCharges:
    def test_a_charge_before_the_switch_costs_the_tariff(self, db, use_strategy):
        use_strategy(DAY_AHEAD, start=SWITCH_DAY)
        market(db, MONDAY_NOON, 100)

        logs = calculate_power_log_costs(db, logs_at((MONDAY_NOON, 10.0)))

        assert (logs[0].kwh_rate, round(logs[0].delta_power_cost, 4)) == (NORMAAL, 3.00)

    def test_a_charge_after_the_switch_costs_the_market_price_with_the_taxes(self, db, use_strategy):
        use_strategy(DAY_AHEAD, start=SWITCH_DAY)
        market(db, TUESDAY_NOON, 150)

        logs = calculate_power_log_costs(db, logs_at((TUESDAY_NOON, 10.0)))

        rate = all_in_price_eur_kwh(150, 0, 0, 21)
        assert logs[0].kwh_rate == pytest.approx(rate)
        assert logs[0].delta_power_cost == pytest.approx(10.0 * rate)

    def test_every_step_is_priced_with_the_period_of_its_measurement(self, db, use_strategy):
        use_strategy(DAY_AHEAD, start=SWITCH_DAY)
        market(db, TUESDAY_NOON, 100)
        market(db, TUESDAY_NOON + timedelta(minutes=15), 300)
        readings = [
            (TUESDAY_NOON, 1.0),
            (TUESDAY_NOON + timedelta(minutes=10), 3.0),
            (TUESDAY_NOON + timedelta(minutes=20), 4.0),
        ]

        logs = calculate_power_log_costs(db, logs_at(*readings))

        cheap, dear = all_in_price_eur_kwh(100, 0, 0, 21), all_in_price_eur_kwh(300, 0, 0, 21)
        assert [log.kwh_rate for log in logs] == pytest.approx([cheap, cheap, dear])
        # The first reading counts in full, the others only the increase since the one before.
        assert [log.delta_power_cost for log in logs] == pytest.approx([1.0 * cheap, 2.0 * cheap, 1.0 * dear])

    def test_a_charge_over_midnight_is_priced_by_the_strategy_of_each_day(self, db, use_strategy):
        use_strategy(DAY_AHEAD, start=SWITCH_DAY)
        before_midnight = datetime(2026, 11, 9, 22, 55)  # 23:55 Dutch time: dal
        after_midnight = datetime(2026, 11, 9, 23, 5)  # 00:05 Dutch time: day ahead
        market(db, datetime(2026, 11, 9, 22, 45), 100)
        market(db, datetime(2026, 11, 9, 23, 0), 100)

        logs = calculate_power_log_costs(db, logs_at((before_midnight, 1.0), (after_midnight, 3.0)))

        day_ahead = all_in_price_eur_kwh(100, 0, 0, 21)
        assert logs[0].kwh_rate == DAL
        assert logs[1].kwh_rate == pytest.approx(day_ahead)
        assert logs[1].delta_power_cost == pytest.approx(2.0 * day_ahead)

    def test_a_missing_market_price_is_not_free(self, db, use_strategy):
        use_strategy(DAY_AHEAD, start=SWITCH_DAY)

        logs = calculate_power_log_costs(db, logs_at((TUESDAY_NOON, 10.0)))

        assert (logs[0].kwh_rate, round(logs[0].delta_power_cost, 4)) == (NORMAAL, 3.00)

    def test_the_total_is_the_sum_of_the_steps(self, db, use_strategy):
        use_strategy(DAY_AHEAD, start=SWITCH_DAY)
        market(db, TUESDAY_NOON, 100)
        market(db, TUESDAY_NOON + timedelta(minutes=15), 300)
        logs = logs_at((TUESDAY_NOON, 1.0), (TUESDAY_NOON + timedelta(minutes=15), 3.0))

        total = total_power_log_cost(logs, PriceLookup(db))

        assert total == pytest.approx(1.0 * all_in_price_eur_kwh(100, 0, 0, 21) + 2.0 * all_in_price_eur_kwh(300, 0, 0, 21))

    def test_a_drop_of_the_charger_counter_still_costs_nothing(self, db, use_strategy):
        use_strategy(DAY_AHEAD, start=SWITCH_DAY)
        market(db, TUESDAY_NOON, 100)

        logs = calculate_power_log_costs(db, logs_at((TUESDAY_NOON, 5.0), (TUESDAY_NOON + timedelta(minutes=5), 4.0)))

        assert logs[1].delta_power_cost == 0.0


class TestCostsInTheApi:
    """The charge reports of the resident and of management are priced by the strategy of the day too."""

    def charge(self, me, make_card, make_transaction, started):
        return make_transaction(make_card(me), logs=[(0, 7.0, 1.0), (5, 7.0, 3.0)], started=started)

    def test_a_resident_sees_the_tariff_for_a_charge_before_the_switch(self, user, me, make_card, make_transaction, use_strategy, db):
        use_strategy(DAY_AHEAD, start=SWITCH_DAY)
        market(db, MONDAY_NOON, 100)
        self.charge(me, make_card, make_transaction, MONDAY_NOON)

        logs = user.get("/charge-transactions/my-transactions").json()[0]["power_logs"]

        assert {log["kwh_rate"] for log in logs} == {NORMAAL}
        assert [round(log["delta_power_cost"], 4) for log in logs] == [0.30, 0.60]

    def test_a_resident_sees_the_market_price_for_a_charge_after_the_switch(self, user, me, make_card, make_transaction, use_strategy, db):
        use_strategy(DAY_AHEAD, start=SWITCH_DAY)
        market(db, TUESDAY_NOON, 150)
        self.charge(me, make_card, make_transaction, TUESDAY_NOON)

        logs = user.get("/charge-transactions/my-transactions").json()[0]["power_logs"]

        rate = all_in_price_eur_kwh(150, 0, 0, 21)
        assert [log["kwh_rate"] for log in logs] == pytest.approx([rate, rate])
        assert [log["delta_power_cost"] for log in logs] == pytest.approx([1.0 * rate, 2.0 * rate])

    def test_management_sees_the_total_by_the_strategy_of_the_day(self, user, me, make_card, make_transaction, use_strategy, db):
        use_strategy(DAY_AHEAD, start=SWITCH_DAY)
        market(db, MONDAY_NOON, 100)
        market(db, TUESDAY_NOON, 150)
        card = make_card(me)
        make_transaction(card, logs=[(0, 7.0, 1.0), (5, 7.0, 3.0)], started=MONDAY_NOON)
        make_transaction(card, logs=[(0, 7.0, 1.0), (5, 7.0, 3.0)], started=TUESDAY_NOON)

        charges = {charge["created"][:10]: charge["total_cost"] for charge in user.get("/charge-transactions/all").json()}

        assert charges["2026-11-09"] == pytest.approx(3.0 * NORMAAL)
        assert charges["2026-11-10"] == pytest.approx(3.0 * all_in_price_eur_kwh(150, 0, 0, 21))

    def test_switching_the_strategy_is_what_changes_a_past_charge_not_the_moment_of_asking(self, user, me, make_card, make_transaction, use_strategy, db):
        market(db, TUESDAY_NOON, 150)
        self.charge(me, make_card, make_transaction, TUESDAY_NOON)
        before = user.get("/charge-transactions/all").json()[0]["total_cost"]

        use_strategy(DAY_AHEAD, start=SWITCH_DAY)
        after = user.get("/charge-transactions/all").json()[0]["total_cost"]

        assert before == pytest.approx(2.0 * NORMAAL + 1.0 * NORMAAL)
        assert after == pytest.approx(3.0 * all_in_price_eur_kwh(150, 0, 0, 21))
