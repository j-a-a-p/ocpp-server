"""The normaal and dal prices per kWh and their history, each with its energy tax, VAT and calculated net price."""
from datetime import date, datetime, timedelta

import pytest

from models import DayAheadPrice

TODAY = date.today()


def prices(user):
    """(price type, total price, end date) of every price in the history."""
    return {(price["price_type"], price["total_price_eur_kwh"], price["end_date"]) for price in user.get("/charging-costs/").json()}


class TestReading:
    def test_needs_a_login(self, client):
        assert client.get("/charging-costs/").status_code == 401
        assert client.get("/charging-costs/active").status_code == 401
        assert client.post("/charging-costs/", json={"kwh_price": 0.4, "start_date": str(TODAY)}).status_code == 401

    def test_the_price_starts_at_thirty_cents(self, user):
        active = user.get("/charging-costs/active").json()

        assert active["kwh_price"] == 0.30
        assert active["end_date"] is None

    def test_the_dal_price_starts_at_twenty_nine_cents(self, user):
        active = user.get("/charging-costs/active").json()

        assert active["kwh_price_dal"] == 0.29

    def test_the_active_price_says_which_tariff_applies_now(self, user):
        active = user.get("/charging-costs/active").json()

        assert active["current_tariff"] in ("normaal", "dal")
        expected = active["kwh_price"] if active["current_tariff"] == "normaal" else active["kwh_price_dal"]
        assert active["current_kwh_price"] == expected

    def test_no_active_price(self, user, tariffs):
        tariffs.clear()

        assert user.get("/charging-costs/active").status_code == 404

    def test_the_history_has_a_normaal_and_a_dal_price(self, user):
        assert prices(user) == {("normaal", 0.30, None), ("dal", 0.29, None)}

    def test_the_history_has_no_day_ahead_market_prices(self, user, db):
        db.add(DayAheadPrice(starts_at=datetime(2026, 11, 29, 12, 0), price_eur_mwh=100))
        db.commit()

        assert {price["price_type"] for price in user.get("/charging-costs/").json()} == {"normaal", "dal"}


class TestTheSplitOfAPrice:
    def test_the_migrated_prices_have_no_energy_tax_and_21_percent_vat(self, user):
        normaal = next(price for price in user.get("/charging-costs/").json() if price["price_type"] == "normaal")

        assert normaal["energy_tax_eur_kwh"] == 0
        assert normaal["vat_percent"] == 21

    def test_the_net_price_is_calculated_without_energy_tax_and_vat(self, user):
        user.post("/charging-costs/", json={
            "kwh_price": 0.363, "kwh_price_dal": 0.242, "energy_tax_eur_kwh": 0.10, "vat_percent": 21, "start_date": str(TODAY),
        })

        listed = {price["price_type"]: price for price in user.get("/charging-costs/").json() if price["end_date"] is None}

        # 0.363 = (0.20 + 0.10) * 1.21
        assert listed["normaal"]["net_price_eur_kwh"] == pytest.approx(0.20)
        assert listed["normaal"]["vat_eur_kwh"] == pytest.approx(0.063)
        assert listed["normaal"]["energy_tax_eur_kwh"] == 0.10
        assert listed["dal"]["net_price_eur_kwh"] == pytest.approx(0.10)

    def test_the_net_price_of_a_price_without_energy_tax_is_the_price_without_vat(self, user):
        listed = {price["price_type"]: price for price in user.get("/charging-costs/").json()}

        assert listed["normaal"]["net_price_eur_kwh"] == pytest.approx(0.30 / 1.21)
        assert listed["dal"]["net_price_eur_kwh"] == pytest.approx(0.29 / 1.21)

    def test_the_active_prices_have_the_split_too(self, user):
        active = user.get("/charging-costs/active").json()

        assert active["normaal"]["net_price_eur_kwh"] == pytest.approx(0.30 / 1.21)
        assert active["dal"]["total_price_eur_kwh"] == 0.29
        assert active["dal"]["vat_percent"] == 21


class TestChangingThePrice:
    def test_new_price_becomes_active_and_the_old_one_ends_the_day_before(self, user):
        start = TODAY + timedelta(days=10)
        day_before = str(start - timedelta(days=1))

        response = user.post("/charging-costs/", json={"kwh_price": 0.45, "start_date": str(start)})

        assert response.status_code == 200
        assert {(price["price_type"], price["total_price_eur_kwh"], price["end_date"]) for price in response.json()} == {
            ("normaal", 0.45, None), ("dal", 0.45, None),
        }
        assert prices(user) == {
            ("normaal", 0.30, day_before), ("dal", 0.29, day_before), ("normaal", 0.45, None), ("dal", 0.45, None),
        }

    def test_price_that_starts_today_is_the_active_one(self, user):
        user.post("/charging-costs/", json={"kwh_price": 0.45, "start_date": str(TODAY)})

        assert user.get("/charging-costs/active").json()["kwh_price"] == 0.45

    def test_new_price_has_a_normaal_and_a_dal_price(self, user):
        response = user.post("/charging-costs/", json={"kwh_price": 0.45, "kwh_price_dal": 0.40, "start_date": str(TODAY)})

        assert response.status_code == 200
        assert {(price["price_type"], price["total_price_eur_kwh"]) for price in response.json()} == {("normaal", 0.45), ("dal", 0.40)}
        active = user.get("/charging-costs/active").json()
        assert (active["kwh_price"], active["kwh_price_dal"]) == (0.45, 0.40)

    def test_without_a_dal_price_dal_costs_the_same_as_normaal(self, user):
        user.post("/charging-costs/", json={"kwh_price": 0.45, "start_date": str(TODAY)})

        assert user.get("/charging-costs/active").json()["kwh_price_dal"] == 0.45

    def test_the_energy_tax_and_vat_are_stored_with_both_prices(self, user):
        response = user.post("/charging-costs/", json={
            "kwh_price": 0.45, "start_date": str(TODAY), "energy_tax_eur_kwh": 0.12, "vat_percent": 9,
        })

        assert response.status_code == 200
        assert {(price["energy_tax_eur_kwh"], price["vat_percent"]) for price in response.json()} == {(0.12, 9)}

    def test_energy_tax_and_vat_are_optional_and_default_to_no_energy_tax_and_21_percent(self, user):
        response = user.post("/charging-costs/", json={"kwh_price": 0.45, "start_date": str(TODAY)})

        assert {(price["energy_tax_eur_kwh"], price["vat_percent"]) for price in response.json()} == {(0, 21)}

    def test_dal_price_must_be_positive(self, user):
        for price in (0, -0.1):
            response = user.post(
                "/charging-costs/", json={"kwh_price": 0.45, "kwh_price_dal": price, "start_date": str(TODAY)}
            )
            assert response.status_code == 400

        assert prices(user) == {("normaal", 0.30, None), ("dal", 0.29, None)}

    def test_price_must_be_positive(self, user):
        for price in (0, -0.1):
            response = user.post("/charging-costs/", json={"kwh_price": price, "start_date": str(TODAY)})
            assert response.status_code == 400

        assert prices(user) == {("normaal", 0.30, None), ("dal", 0.29, None)}

    def test_energy_tax_cannot_be_negative(self, user):
        response = user.post("/charging-costs/", json={"kwh_price": 0.45, "start_date": str(TODAY), "energy_tax_eur_kwh": -0.01})

        assert response.status_code == 400
        assert prices(user) == {("normaal", 0.30, None), ("dal", 0.29, None)}

    def test_vat_must_be_between_0_and_100_percent(self, user):
        for vat in (-1, 101):
            response = user.post("/charging-costs/", json={"kwh_price": 0.45, "start_date": str(TODAY), "vat_percent": vat})
            assert response.status_code == 400

    def test_the_energy_tax_and_vat_cannot_be_more_than_the_price(self, user):
        # The net price would be 0.20 / 1.21 - 0.20, which is below zero.
        response = user.post("/charging-costs/", json={"kwh_price": 0.20, "start_date": str(TODAY), "energy_tax_eur_kwh": 0.20})

        assert response.status_code == 400
        assert "more than the price" in response.json()["detail"]

    def test_start_date_cannot_be_before_the_end_of_an_earlier_price(self, user):
        user.post("/charging-costs/", json={"kwh_price": 0.45, "start_date": str(TODAY)})

        response = user.post("/charging-costs/", json={"kwh_price": 0.50, "start_date": str(TODAY - timedelta(days=5))})

        assert response.status_code == 400
        assert "earlier than the last known end date" in response.json()["detail"]

    def test_invalid_input(self, user):
        assert user.post("/charging-costs/", json={"kwh_price": "cheap", "start_date": str(TODAY)}).status_code == 422
