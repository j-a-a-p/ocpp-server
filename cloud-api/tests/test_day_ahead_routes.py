"""The energy price settings and the next 24 hours of day-ahead prices. Manager only."""
from datetime import datetime, timedelta, timezone

import pytest

from models import DayAheadPrice, Price, StationMaxPower
from tariff import LOCAL_TIMEZONE

SETTINGS = {
    "price_type": "normaal_dal",
    "energy_target_kwh": 0,
    "deadline_time": "07:00",
    "markup_eur_kwh": 0,
    "energy_tax_eur_kwh": 0,
    "vat_percent": 21,
}


def quarter_hour_now() -> datetime:
    """The start of the current 15-minute period, in UTC without timezone, like the stored periods."""
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    return now.replace(minute=now.minute // 15 * 15, second=0, microsecond=0)


def seed_prices(db, count: int, price_of, first: datetime | None = None):
    """Stores `count` consecutive day-ahead market prices (EUR/MWh) from `first` (default: a little before the
    current period)."""
    start = first or quarter_hour_now() - timedelta(minutes=15)
    for index in range(count):
        db.add(DayAheadPrice(starts_at=start + timedelta(minutes=15 * index), price_eur_mwh=price_of(index)))
    db.commit()
    return start


class TestAccess:
    def test_needs_a_login(self, client):
        assert client.get("/energy-price").status_code == 401
        assert client.get("/day-ahead-prices/next-24h").status_code == 401

    def test_only_managers_can_read_or_change_the_energy_price(self, make_resident, login_as):
        resident = login_as(make_resident(email="resident@example.com", roles="resident"))

        assert resident.get("/energy-price").status_code == 403
        assert resident.put("/energy-price", json=SETTINGS).status_code == 403
        assert resident.get("/day-ahead-prices/next-24h").status_code == 403


class TestEnergyPrice:
    def test_it_starts_with_the_normaal_and_dal_tariffs_and_no_markup_or_tax(self, user):
        settings = user.get("/energy-price").json()

        assert settings["price_type"] == "normaal_dal"
        assert settings["vat_percent"] == 21
        assert settings["energy_tax_eur_kwh"] == 0
        assert settings["deadline_time"] == "07:00"
        assert settings["max_power_kw"] is None

    def test_there_is_no_grid_fee_or_fixed_cost(self, user):
        settings = user.get("/energy-price").json()

        assert "grid_fee_eur_kwh" not in settings
        assert "fixed_monthly_eur" not in settings

    def test_the_markup_the_energy_tax_and_the_target_are_saved(self, user):
        update = {
            **SETTINGS,
            "price_type": "day_ahead_15min",
            "energy_target_kwh": 30,
            "deadline_time": "06:30",
            "markup_eur_kwh": 0.02,
            "energy_tax_eur_kwh": 0.1,
        }

        response = user.put("/energy-price", json=update)

        assert response.status_code == 200
        saved = user.get("/energy-price").json()
        assert {key: saved[key] for key in update} == update

    def test_the_maximum_power_is_the_lowest_one_the_stations_reported(self, user, db):
        db.add_all([StationMaxPower(station_id="CP1", max_power_kw=7.36), StationMaxPower(station_id="CP2", max_power_kw=11.0)])
        db.commit()

        assert user.get("/energy-price").json()["max_power_kw"] == 7.36

    def test_the_maximum_power_cannot_be_set_from_the_energy_price(self, user):
        user.put("/energy-price", json={**SETTINGS, "max_power_kw": 99})

        assert user.get("/energy-price").json()["max_power_kw"] is None

    def test_invalid_values_are_refused(self, user):
        invalid = [
            {"price_type": "cheapest"},
            {"price_type": "fixed_tariff"},
            {"deadline_time": "25:00"},
            {"deadline_time": "7 o'clock"},
            {"vat_percent": 150},
            {"markup_eur_kwh": -0.01},
            {"energy_tax_eur_kwh": -0.01},
            {"energy_target_kwh": -5},
        ]
        for change in invalid:
            assert user.put("/energy-price", json={**SETTINGS, **change}).status_code == 422, change

    def test_saving_does_not_change_the_stored_day_ahead_log(self, user, db):
        start = seed_prices(db, 4, lambda index: 100.0 + index)

        user.put("/energy-price", json={**SETTINGS, "energy_tax_eur_kwh": 0.10, "markup_eur_kwh": 0.02})

        db.expire_all()
        stored = [(row.starts_at, row.price_eur_mwh) for row in db.query(DayAheadPrice).order_by(DayAheadPrice.starts_at)]
        assert stored == [(start + timedelta(minutes=15 * index), 100.0 + index) for index in range(4)]

    def test_saving_changes_the_price_that_is_read_from_the_log(self, user, db):
        seed_prices(db, 100, lambda index: 100.0)
        before = user.get("/day-ahead-prices/next-24h").json()["periods"][0]["total_price_eur_kwh"]

        user.put("/energy-price", json={**SETTINGS, "energy_tax_eur_kwh": 0.10})

        after = user.get("/day-ahead-prices/next-24h").json()["periods"][0]["total_price_eur_kwh"]
        assert before == pytest.approx(0.121)
        assert after == pytest.approx(0.242)

    def test_saving_does_not_change_the_tariffs(self, user, db):
        user.put("/energy-price", json={**SETTINGS, "energy_tax_eur_kwh": 0.10})

        db.expire_all()
        tariffs = db.query(Price).filter(Price.price_type.in_(["normaal", "dal"])).all()
        assert {(price.price_type, price.total_price_eur_kwh, price.energy_tax_eur_kwh) for price in tariffs} == {
            ("normaal", 0.30, 0), ("dal", 0.29, 0),
        }


class TestNext24Hours:
    def test_every_period_is_split_into_net_price_energy_tax_vat_and_total(self, user, db):
        user.put("/energy-price", json={**SETTINGS, "markup_eur_kwh": 0.02, "energy_tax_eur_kwh": 0.10})
        seed_prices(db, 100, lambda index: 150.0)

        response = user.get("/day-ahead-prices/next-24h")

        assert response.status_code == 200
        periods = response.json()["periods"]
        assert len(periods) == 96
        # 150 EUR/MWh is 0.15 EUR/kWh; with the markup 0.17 net. Energy tax 0.10. VAT of 21% over 0.27 is 0.0567.
        assert periods[0]["market_price_eur_mwh"] == 150.0
        assert periods[0]["net_price_eur_kwh"] == pytest.approx(0.17)
        assert periods[0]["energy_tax_eur_kwh"] == 0.10
        assert periods[0]["vat_percent"] == 21
        assert periods[0]["vat_eur_kwh"] == pytest.approx(0.0567)
        assert periods[0]["total_price_eur_kwh"] == pytest.approx(0.3267)

    def test_only_the_periods_from_the_current_one_on_are_listed(self, user, db):
        # The first stored period is the one before the current period: it is not in the next 24 hours.
        seed_prices(db, 3, lambda index: 150.0)

        periods = user.get("/day-ahead-prices/next-24h").json()["periods"]

        assert len(periods) == 2

    def test_the_tariffs_plan_no_charging(self, user, db):
        seed_prices(db, 100, lambda index: 150.0)

        body = user.get("/day-ahead-prices/next-24h").json()

        assert body["price_type"] == "normaal_dal"
        assert body["deadline"] is None
        assert all(period["planned_power_kw"] is None for period in body["periods"])

    def test_the_day_ahead_plan_fills_the_cheapest_periods_before_the_deadline(self, user, db):
        # A deadline three hours away: the two cheapest periods are inside it.
        deadline = (datetime.now(LOCAL_TIMEZONE) + timedelta(hours=3)).strftime("%H:%M")
        db.add(StationMaxPower(station_id="CP1", max_power_kw=4.0))
        db.commit()
        seed_prices(db, 100, lambda index: 10.0 if index in (1, 2) else 100.0)
        user.put("/energy-price", json={**SETTINGS, "price_type": "day_ahead_15min", "energy_target_kwh": 2, "deadline_time": deadline})

        body = user.get("/day-ahead-prices/next-24h").json()

        assert body["price_type"] == "day_ahead_15min"
        assert body["max_power_kw"] == 4.0
        assert body["planned_kwh"] == pytest.approx(2)
        assert body["feasible"] is True
        charging = [period for period in body["periods"] if period["planned_power_kw"]]
        assert len(charging) == 2
        assert all(period["market_price_eur_mwh"] == 10.0 for period in charging)
        assert all(period["planned_power_kw"] == pytest.approx(4.0) for period in charging)

    def test_the_plan_follows_the_total_price_including_the_taxes(self, user, db):
        # The energy tax is the same for every period, so the cheapest periods stay the cheapest.
        deadline = (datetime.now(LOCAL_TIMEZONE) + timedelta(hours=3)).strftime("%H:%M")
        db.add(StationMaxPower(station_id="CP1", max_power_kw=4.0))
        db.commit()
        user.put("/energy-price", json={**SETTINGS, "energy_tax_eur_kwh": 0.10, "markup_eur_kwh": 0.02})
        seed_prices(db, 100, lambda index: 10.0 if index in (1, 2) else 100.0)
        user.put("/energy-price", json={
            **SETTINGS, "price_type": "day_ahead_15min", "energy_target_kwh": 2, "deadline_time": deadline,
            "energy_tax_eur_kwh": 0.10, "markup_eur_kwh": 0.02,
        })

        body = user.get("/day-ahead-prices/next-24h").json()

        charging = [period for period in body["periods"] if period["planned_power_kw"]]
        assert [period["market_price_eur_mwh"] for period in charging] == [10.0, 10.0]

    def test_no_plan_is_made_without_a_reported_maximum_power(self, user, db):
        seed_prices(db, 100, lambda index: 10.0)
        user.put("/energy-price", json={**SETTINGS, "price_type": "day_ahead_15min", "energy_target_kwh": 2})

        body = user.get("/day-ahead-prices/next-24h").json()

        assert body["max_power_kw"] is None
        assert body["planned_kwh"] is None
        assert all(period["planned_power_kw"] is None for period in body["periods"])

    def test_a_plan_is_not_judged_before_the_prices_reach_the_deadline(self, user, db):
        deadline = (datetime.now(LOCAL_TIMEZONE) + timedelta(hours=3)).strftime("%H:%M")
        db.add(StationMaxPower(station_id="CP1", max_power_kw=4.0))
        db.commit()
        seed_prices(db, 4, lambda index: 10.0)  # only one hour of prices is stored
        user.put("/energy-price", json={**SETTINGS, "price_type": "day_ahead_15min", "energy_target_kwh": 2, "deadline_time": deadline})

        body = user.get("/day-ahead-prices/next-24h").json()

        assert body["prices_until"] is not None
        assert body["feasible"] is None

    def test_a_target_the_stations_cannot_reach_is_not_feasible(self, user, db):
        deadline = (datetime.now(LOCAL_TIMEZONE) + timedelta(hours=3)).strftime("%H:%M")
        db.add(StationMaxPower(station_id="CP1", max_power_kw=1.0))
        db.commit()
        seed_prices(db, 100, lambda index: 10.0)
        user.put("/energy-price", json={**SETTINGS, "price_type": "day_ahead_15min", "energy_target_kwh": 50, "deadline_time": deadline})

        body = user.get("/day-ahead-prices/next-24h").json()

        assert body["feasible"] is False
        assert body["planned_kwh"] < 50
