"""The month by month analysis: the cost per pricing strategy (manager) and the usage (resident).

The migrations start with 0.30 normaal and 0.29 dal. Dutch time is UTC+1 in the winter and UTC+2 in the summer.
Tuesday 2026-11-10 12:00 UTC is 13:00 in the Netherlands: normaal. Saturday 2026-11-14 12:00 UTC is dal.
"""
from datetime import date, datetime

import pytest

import analysis
from models import DayAheadPrice
from pricing import all_in_price_eur_kwh
from tariff import LOCAL_TIMEZONE

NORMAAL_DAL = "normaal_dal"
DAY_AHEAD = "day_ahead_15min"
NORMAAL = 0.30
DAL = 0.29

TUESDAY_NOON = datetime(2026, 11, 10, 12, 0)
SATURDAY_NOON = datetime(2026, 11, 14, 12, 0)
JULY_NOON = datetime(2026, 7, 7, 12, 0)  # a Tuesday, 14:00 Dutch time


@pytest.fixture(autouse=True)
def today_is_mid_december_2026(monkeypatch):
    """The past twelve months are January to December 2026."""
    monkeypatch.setattr(analysis, "local_now", lambda: datetime(2026, 12, 15, 12, 0, tzinfo=LOCAL_TIMEZONE))


def market(db, moment: datetime, eur_mwh: float) -> None:
    db.add(DayAheadPrice(starts_at=moment, price_eur_mwh=eur_mwh))
    db.commit()


def by_month(response) -> dict[tuple[int, int], dict]:
    return {(month["year"], month["month"]): month for month in response.json()["months"]}


class TestStrategyCosts:
    def costs(self, user):
        response = user.get("/analysis/strategy-costs")
        assert response.status_code == 200
        return response

    def test_every_strategy_prices_the_same_energy(self, user, me, make_card, make_transaction, db):
        market(db, TUESDAY_NOON, 150)
        make_transaction(make_card(me), logs=[(0, 7.0, 10.0)], started=TUESDAY_NOON)

        month = by_month(self.costs(user))[(2026, 11)]

        assert month["energy_kwh"] == pytest.approx(10.0)
        assert month["normaal_dal_cost"] == pytest.approx(10.0 * NORMAAL)
        assert month["day_ahead_cost"] == pytest.approx(10.0 * all_in_price_eur_kwh(150, 0, 0, 21))
        assert month["day_ahead_coverage"] == 1.0

    def test_the_tariff_is_chosen_per_measurement(self, user, me, make_card, make_transaction):
        card = make_card(me)
        make_transaction(card, logs=[(0, 7.0, 10.0)], started=TUESDAY_NOON)
        make_transaction(card, logs=[(0, 7.0, 5.0)], started=SATURDAY_NOON)

        month = by_month(self.costs(user))[(2026, 11)]

        assert month["normaal_dal_cost"] == pytest.approx(10.0 * NORMAAL + 5.0 * DAL)

    def test_only_the_increase_of_the_meter_counts_within_a_charge(self, user, me, make_card, make_transaction):
        make_transaction(make_card(me), logs=[(0, 7.0, 2.0), (10, 7.0, 5.0), (20, 7.0, 4.0), (30, 7.0, 6.0)], started=TUESDAY_NOON)

        month = by_month(self.costs(user))[(2026, 11)]

        # 2 + 3, then the meter drops (0) and goes up again by 2.
        assert month["energy_kwh"] == pytest.approx(7.0)

    def test_the_billed_cost_follows_the_strategy_of_each_day(self, user, me, make_card, make_transaction, use_strategy, db):
        use_strategy(DAY_AHEAD, start=date(2026, 11, 14))
        market(db, TUESDAY_NOON, 150)
        market(db, SATURDAY_NOON, 100)
        card = make_card(me)
        make_transaction(card, logs=[(0, 7.0, 10.0)], started=TUESDAY_NOON)
        make_transaction(card, logs=[(0, 7.0, 5.0)], started=SATURDAY_NOON)

        month = by_month(self.costs(user))[(2026, 11)]

        assert month["billed_cost"] == pytest.approx(10.0 * NORMAAL + 5.0 * all_in_price_eur_kwh(100, 0, 0, 21))
        assert month["billed_strategy"] == "mixed"

    def test_the_billed_strategy_is_the_one_of_the_month_when_it_did_not_change(self, user, me, make_card, make_transaction, use_strategy):
        use_strategy(DAY_AHEAD, start=date(2026, 11, 20))
        card = make_card(me)
        make_transaction(card, logs=[(0, 7.0, 1.0)], started=TUESDAY_NOON)
        make_transaction(card, logs=[(0, 7.0, 1.0)], started=datetime(2026, 12, 8, 12, 0))

        months = by_month(self.costs(user))

        assert months[(2026, 11)]["billed_strategy"] == NORMAAL_DAL
        assert months[(2026, 12)]["billed_strategy"] == DAY_AHEAD

    def test_the_strategy_in_force_today_is_given(self, user, use_strategy):
        assert self.costs(user).json()["current_strategy"] == NORMAAL_DAL

        use_strategy(DAY_AHEAD)

        assert self.costs(user).json()["current_strategy"] == DAY_AHEAD

    def test_energy_without_a_market_price_is_priced_with_the_tariff_and_left_out_of_the_coverage(self, user, me, make_card, make_transaction, db):
        market(db, TUESDAY_NOON, 150)
        card = make_card(me)
        make_transaction(card, logs=[(0, 7.0, 10.0)], started=TUESDAY_NOON)
        make_transaction(card, logs=[(0, 7.0, 10.0)], started=datetime(2026, 11, 11, 12, 0))  # no market price stored

        month = by_month(self.costs(user))[(2026, 11)]

        assert month["day_ahead_coverage"] == pytest.approx(0.5)
        assert month["day_ahead_cost"] == pytest.approx(10.0 * all_in_price_eur_kwh(150, 0, 0, 21) + 10.0 * NORMAAL)

    def test_a_negative_market_price_makes_the_energy_cheaper(self, user, me, make_card, make_transaction, db):
        market(db, TUESDAY_NOON, -50)
        make_transaction(make_card(me), logs=[(0, 7.0, 10.0)], started=TUESDAY_NOON)

        assert by_month(self.costs(user))[(2026, 11)]["day_ahead_cost"] == pytest.approx(10.0 * -0.05 * 1.21)

    def test_the_settings_of_each_period_are_used_for_the_day_ahead_price(self, user, me, make_card, make_transaction, db):
        from models import EnergyPriceVersion
        db.add(EnergyPriceVersion(valid_from=datetime(2026, 11, 1), markup_eur_kwh=0.02, energy_tax_eur_kwh=0.10, vat_percent=9))
        db.commit()
        market(db, TUESDAY_NOON, 150)
        make_transaction(make_card(me), logs=[(0, 7.0, 10.0)], started=TUESDAY_NOON)

        # (0.150 + 0.02 + 0.10) * 1.09
        assert by_month(self.costs(user))[(2026, 11)]["day_ahead_cost"] == pytest.approx(10.0 * 0.2943)

    def test_a_month_belongs_to_the_dutch_date_of_the_measurement(self, user, me, make_card, make_transaction):
        # 23:30 UTC on the 30th of November is 00:30 on the 1st of December in the Netherlands.
        card = make_card(me)
        make_transaction(card, logs=[(0, 7.0, 1.0)], started=TUESDAY_NOON)  # so that November is a month with energy
        make_transaction(card, logs=[(0, 7.0, 4.0)], started=datetime(2026, 11, 30, 23, 30))

        months = by_month(self.costs(user))

        assert months[(2026, 12)]["energy_kwh"] == pytest.approx(4.0)
        assert months[(2026, 11)]["energy_kwh"] == pytest.approx(1.0)

    def test_months_in_between_without_charges_are_zero_and_the_months_are_oldest_first(self, user, me, make_card, make_transaction):
        card = make_card(me)
        make_transaction(card, logs=[(0, 7.0, 1.0)], started=JULY_NOON)
        make_transaction(card, logs=[(0, 7.0, 1.0)], started=TUESDAY_NOON)

        months = self.costs(user).json()["months"]
        keys = [(month["year"], month["month"]) for month in months]

        assert keys[:5] == [(2026, 7), (2026, 8), (2026, 9), (2026, 10), (2026, 11)]
        august = by_month(self.costs(user))[(2026, 8)]
        assert (august["energy_kwh"], august["normaal_dal_cost"], august["billed_strategy"]) == (0.0, 0.0, None)
        assert august["day_ahead_coverage"] == 1.0

    def test_only_the_past_twelve_months_are_compared(self, user, me, make_card, make_transaction):
        card = make_card(me)
        make_transaction(card, logs=[(0, 7.0, 1.0)], started=datetime(2025, 12, 31, 12, 0))  # a month too old
        make_transaction(card, logs=[(0, 7.0, 2.0)], started=datetime(2026, 1, 6, 12, 0))
        make_transaction(card, logs=[(0, 7.0, 3.0)], started=TUESDAY_NOON)

        months = self.costs(user).json()["months"]

        assert [(month["year"], month["month"]) for month in months] == [(2026, number) for number in range(1, 13)]
        assert sum(month["energy_kwh"] for month in months) == pytest.approx(5.0)

    def test_the_window_starts_at_the_first_month_with_energy_in_it(self, user, me, make_card, make_transaction):
        card = make_card(me)
        make_transaction(card, logs=[(0, 7.0, 1.0)], started=datetime(2025, 6, 3, 12, 0))
        make_transaction(card, logs=[(0, 7.0, 1.0)], started=TUESDAY_NOON)

        months = self.costs(user).json()["months"]

        assert [(month["year"], month["month"]) for month in months] == [(2026, 11), (2026, 12)]

    def test_charges_older_than_twelve_months_only_give_nothing(self, user, me, make_card, make_transaction):
        make_transaction(make_card(me), logs=[(0, 7.0, 1.0)], started=datetime(2025, 6, 3, 12, 0))

        assert self.costs(user).json()["months"] == []

    def test_the_period_of_the_data_is_given(self, user, me, make_card, make_transaction, db):
        market(db, TUESDAY_NOON, 150)
        market(db, SATURDAY_NOON, 150)
        make_transaction(make_card(me), logs=[(0, 7.0, 1.0)], started=JULY_NOON)

        body = self.costs(user).json()

        assert body["charges_from"] == "2026-07-07"
        assert (body["day_ahead_prices_from"], body["day_ahead_prices_until"]) == ("2026-11-10", "2026-11-14")

    def test_without_charges_there_is_nothing_to_compare(self, user):
        body = self.costs(user).json()

        assert body["months"] == []
        assert (body["charges_from"], body["day_ahead_prices_from"], body["day_ahead_prices_until"]) == (None, None, None)

    def test_only_a_manager_can_see_it(self, client, make_resident, login_as):
        assert client.get("/analysis/strategy-costs").status_code == 401
        only_resident = login_as(make_resident(email="anna@example.com", roles="resident"))
        assert only_resident.get("/analysis/strategy-costs").status_code == 403


class TestUsage:
    def usage(self, user):
        response = user.get("/analysis/usage")
        assert response.status_code == 200
        return by_month(response)

    @pytest.fixture
    def neighbour_card(self, make_resident, make_card):
        return make_card(make_resident(email="anna@example.com", full_name="Anna Neighbour", roles="resident"), rfid="04DDEEFF")

    def test_the_total_is_of_everybody_and_the_personal_part_is_my_own_cards(self, user, me, make_card, neighbour_card, make_transaction):
        make_transaction(make_card(me), logs=[(0, 7.0, 10.0)], started=TUESDAY_NOON)
        make_transaction(neighbour_card, logs=[(0, 7.0, 30.0)], started=TUESDAY_NOON)

        month = self.usage(user)[(2026, 11)]

        assert month["total_kwh"] == pytest.approx(40.0)
        assert month["my_kwh"] == pytest.approx(10.0)
        assert month["my_cost"] == pytest.approx(10.0 * NORMAAL)

    def test_the_cost_is_what_the_charge_reports_show(self, user, me, make_card, make_transaction, use_strategy, db):
        use_strategy(DAY_AHEAD, start=date(2026, 11, 1))
        market(db, TUESDAY_NOON, 150)
        make_transaction(make_card(me), logs=[(0, 7.0, 10.0)], started=TUESDAY_NOON)

        month = self.usage(user)[(2026, 11)]
        reported = sum(log["delta_power_cost"] for log in user.get("/charge-transactions/my-transactions").json()[0]["power_logs"])

        assert month["my_cost"] == pytest.approx(10.0 * all_in_price_eur_kwh(150, 0, 0, 21))
        assert month["my_cost"] == pytest.approx(reported)

    def test_all_my_cards_count(self, user, me, make_card, make_transaction):
        make_transaction(make_card(me, rfid="04AA0001"), logs=[(0, 7.0, 1.0)], started=TUESDAY_NOON)
        make_transaction(make_card(me, rfid="04AA0002"), logs=[(0, 7.0, 2.0)], started=SATURDAY_NOON)

        assert self.usage(user)[(2026, 11)]["my_kwh"] == pytest.approx(3.0)

    def test_a_month_without_my_charges_has_the_total_only(self, user, neighbour_card, make_transaction):
        make_transaction(neighbour_card, logs=[(0, 7.0, 30.0)], started=TUESDAY_NOON)

        month = self.usage(user)[(2026, 11)]

        assert (month["total_kwh"], month["my_kwh"], month["my_cost"]) == (pytest.approx(30.0), 0.0, 0.0)

    def test_months_without_charges_are_zero_and_oldest_first(self, user, me, make_card, make_transaction):
        card = make_card(me)
        make_transaction(card, logs=[(0, 7.0, 1.0)], started=JULY_NOON)
        make_transaction(card, logs=[(0, 7.0, 1.0)], started=TUESDAY_NOON)

        response = user.get("/analysis/usage").json()
        keys = [(month["year"], month["month"]) for month in response["months"]]

        assert keys[:5] == [(2026, 7), (2026, 8), (2026, 9), (2026, 10), (2026, 11)]
        assert by_month(user.get("/analysis/usage"))[(2026, 9)]["total_kwh"] == 0.0

    def test_no_charges_gives_no_months(self, user):
        assert user.get("/analysis/usage").json() == {"current_strategy": NORMAAL_DAL, "months": []}

    def test_nothing_is_told_about_the_others(self, user, neighbour_card, make_transaction):
        make_transaction(neighbour_card, logs=[(0, 7.0, 30.0)], started=TUESDAY_NOON)

        month = user.get("/analysis/usage").json()["months"][0]

        assert set(month) == {"year", "month", "month_name", "total_kwh", "my_kwh", "my_cost", "my_normaal_dal_cost", "my_day_ahead_cost"}
        assert (month["my_kwh"], month["my_cost"], month["my_normaal_dal_cost"], month["my_day_ahead_cost"]) == (0.0, 0.0, 0.0, 0.0)

    def test_my_charges_are_priced_with_each_strategy_too(self, user, me, make_card, neighbour_card, make_transaction, use_strategy, db):
        use_strategy(DAY_AHEAD, start=date(2026, 11, 1))
        market(db, TUESDAY_NOON, 150)
        make_transaction(make_card(me), logs=[(0, 7.0, 10.0)], started=TUESDAY_NOON)
        make_transaction(neighbour_card, logs=[(0, 7.0, 30.0)], started=TUESDAY_NOON)

        month = self.usage(user)[(2026, 11)]

        day_ahead = 10.0 * all_in_price_eur_kwh(150, 0, 0, 21)
        assert month["my_normaal_dal_cost"] == pytest.approx(10.0 * NORMAAL)
        assert month["my_day_ahead_cost"] == pytest.approx(day_ahead)
        assert month["my_cost"] == pytest.approx(day_ahead)

    def test_only_the_past_twelve_months_are_given(self, user, me, make_card, make_transaction):
        card = make_card(me)
        make_transaction(card, logs=[(0, 7.0, 1.0)], started=datetime(2025, 12, 31, 12, 0))
        make_transaction(card, logs=[(0, 7.0, 2.0)], started=datetime(2026, 1, 6, 12, 0))

        months = user.get("/analysis/usage").json()["months"]

        assert [(month["year"], month["month"]) for month in months] == [(2026, number) for number in range(1, 13)]
        assert sum(month["my_kwh"] for month in months) == pytest.approx(2.0)

    def test_a_resident_who_is_not_a_manager_can_see_it(self, make_resident, make_card, login_as, make_transaction):
        anna = make_resident(email="anna@example.com", roles="resident")
        make_transaction(make_card(anna), logs=[(0, 7.0, 5.0)], started=TUESDAY_NOON)

        month = by_month(login_as(anna).get("/analysis/usage"))[(2026, 11)]

        assert month["my_kwh"] == pytest.approx(5.0)

    def test_it_needs_a_login(self, client):
        assert client.get("/analysis/usage").status_code == 401
