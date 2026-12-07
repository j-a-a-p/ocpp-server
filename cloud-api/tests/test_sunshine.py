"""The sunshine forecast of Open-Meteo for the sunshine charging profile.

Open-Meteo is never reached: the HTTP call is replaced by a fake response.
"""
from datetime import datetime, timedelta, timezone

import pytest

import sunshine
from models import Settings, SunshineHour


class FakeResponse:
    def __init__(self, data):
        self._data = data

    def raise_for_status(self):
        pass

    def json(self):
        return self._data


def open_meteo(stamps, watts):
    return {"hourly": {"time": stamps, "shortwave_radiation": watts}}


def unix(moment: datetime) -> int:
    return int(moment.replace(tzinfo=timezone.utc).timestamp())


def set_location(db, latitude=52.37, longitude=4.89):
    settings = db.get(Settings, 1) or Settings(id=1)
    settings.latitude, settings.longitude = latitude, longitude
    db.add(settings)
    db.commit()


class TestFetching:
    def test_a_value_belongs_to_the_hour_before_its_timestamp(self, monkeypatch):
        # The 20:00 value is the sun between 19:00 and 20:00.
        monkeypatch.setattr(sunshine.requests, "get", lambda url, params, timeout: FakeResponse(
            open_meteo([unix(datetime(2026, 6, 15, 20)), unix(datetime(2026, 6, 15, 21))], [850.0, 210.0])
        ))

        hours = sunshine.fetch_sunshine(52.37, 4.89)

        assert hours == [(datetime(2026, 6, 15, 19), 850.0), (datetime(2026, 6, 15, 20), 210.0)]

    def test_the_request_asks_for_hourly_sunshine_in_utc_for_the_location(self, monkeypatch):
        asked = {}

        def fake_get(url, params, timeout):
            asked.update(url=url, params=params, timeout=timeout)
            return FakeResponse(open_meteo([], []))

        monkeypatch.setattr(sunshine.requests, "get", fake_get)

        sunshine.fetch_sunshine(52.37, 4.89)

        assert asked["url"] == "https://api.open-meteo.com/v1/forecast"
        assert asked["params"]["latitude"] == 52.37
        assert asked["params"]["longitude"] == 4.89
        assert asked["params"]["hourly"] == "shortwave_radiation"
        assert asked["params"]["timezone"] == "UTC"
        assert asked["params"]["timeformat"] == "unixtime"
        assert asked["timeout"] > 0

    def test_hours_without_a_value_are_skipped_and_a_negative_value_is_no_sun(self, monkeypatch):
        monkeypatch.setattr(sunshine.requests, "get", lambda url, params, timeout: FakeResponse(
            open_meteo(
                [unix(datetime(2026, 6, 15, 1)), unix(datetime(2026, 6, 15, 2)), unix(datetime(2026, 6, 15, 3))],
                [None, 900.0, -5.0],
            )
        ))

        hours = sunshine.fetch_sunshine(0, 0)

        assert hours == [(datetime(2026, 6, 15, 1), 900.0), (datetime(2026, 6, 15, 2), 0.0)]

    def test_times_and_values_that_do_not_match_are_an_error(self, monkeypatch):
        monkeypatch.setattr(sunshine.requests, "get", lambda url, params, timeout: FakeResponse(
            open_meteo([unix(datetime(2026, 6, 15, 1))], [])
        ))

        with pytest.raises(ValueError):
            sunshine.fetch_sunshine(0, 0)


class TestStoring:
    def test_a_retrieval_replaces_the_hours(self, db, session_factory, sunshine_fetches):
        set_location(db)
        db.add(SunshineHour(starts_at=datetime(2026, 6, 1, 0), irradiance_w_m2=10))
        db.commit()

        stored = sunshine.retrieve()

        assert stored == 2
        db.expire_all()
        assert [(hour.starts_at, hour.irradiance_w_m2) for hour in db.query(SunshineHour).order_by(SunshineHour.starts_at)] == [
            (datetime(2026, 6, 15, 10), 900.0), (datetime(2026, 6, 15, 11), 0.0),
        ]

    def test_without_a_location_nothing_is_fetched_and_the_hours_are_removed(self, db, sunshine_fetches):
        db.add(SunshineHour(starts_at=datetime(2026, 6, 1, 0), irradiance_w_m2=10))
        db.commit()

        assert sunshine.retrieve() == 0

        db.expire_all()
        assert db.query(SunshineHour).count() == 0
        assert sunshine_fetches == []

    def test_a_forecast_of_a_place_that_is_no_longer_set_is_dropped(self, db, session_factory, monkeypatch, sunshine_fetches):
        set_location(db)

        def fetch_while_the_location_changes(latitude, longitude):
            set_location(db, 40.0, -3.7)
            return [(datetime(2026, 6, 15, 10), 900.0)]

        monkeypatch.setattr(sunshine, "fetch_sunshine", fetch_while_the_location_changes)

        assert sunshine.retrieve() == 0

        db.expire_all()
        assert db.query(SunshineHour).count() == 0

    def test_a_failure_is_logged_in_the_background(self, db, monkeypatch, sunshine_fetches, caplog):
        set_location(db)

        def broken(latitude, longitude):
            raise RuntimeError("Open-Meteo is down")

        monkeypatch.setattr(sunshine, "fetch_sunshine", broken)

        sunshine.retrieve_in_background()

        assert "Sunshine retrieval failed" in caplog.text


class TestWhenARetrievalIsDue:
    NOW = datetime(2026, 6, 15, 10, 20)

    @pytest.fixture(autouse=True)
    def use_test_database(self, sunshine_fetches):
        pass

    def store(self, db, hours, fetched_at):
        for hour in hours:
            db.add(SunshineHour(starts_at=hour, irradiance_w_m2=0, fetched_at=fetched_at))
        db.commit()

    def test_not_without_a_location_and_without_hours(self, db):
        assert not sunshine.is_due(self.NOW)

    def test_without_a_location_old_hours_are_still_to_be_removed(self, db):
        self.store(db, [datetime(2026, 6, 15, 10)], self.NOW)

        assert sunshine.is_due(self.NOW)

    def test_with_a_location_and_no_hours(self, db):
        set_location(db)

        assert sunshine.is_due(self.NOW)

    def test_not_when_the_forecast_is_fresh_and_has_the_current_hour(self, db):
        set_location(db)
        self.store(db, [datetime(2026, 6, 15, 10), datetime(2026, 6, 15, 11)], self.NOW - timedelta(hours=1))

        assert not sunshine.is_due(self.NOW)

    def test_when_the_forecast_is_old(self, db):
        set_location(db)
        self.store(db, [datetime(2026, 6, 15, 10)], self.NOW - sunshine.REFRESH_EVERY)

        assert sunshine.is_due(self.NOW)

    def test_when_the_current_hour_is_not_in_the_forecast(self, db):
        set_location(db)
        self.store(db, [datetime(2026, 6, 15, 11)], self.NOW)

        assert sunshine.is_due(self.NOW)
