"""The daily retrieval of the day-ahead prices: periods of 15 minutes, storage, completeness and the schedule.

Energy-Charts is never reached: the HTTP call is replaced by a fake response.
"""
from datetime import date, datetime, timedelta

import pytest

import day_ahead
from models import DayAheadPrice
from tariff import LOCAL_TIMEZONE


def periods_of_day(day: date, price: float = 100.0) -> list[tuple[datetime, float]]:
    """The 15-minute periods of a local day, as the retrieval stores them: (UTC start, EUR/MWh)."""
    start, end = day_ahead.local_day_bounds_utc(day)
    count = int((end - start) / timedelta(minutes=15))
    return [(start + timedelta(minutes=15 * index), price) for index in range(count)]


class FakeResponse:
    def __init__(self, data):
        self._data = data

    def raise_for_status(self):
        pass

    def json(self):
        return self._data


def energy_charts(stamps, prices, unit="EUR / MWh"):
    return {"unit": unit, "unix_seconds": stamps, "price": prices}


class TestPeriodsOfTheDay:
    def test_a_normal_day_has_96_periods(self):
        assert day_ahead.periods_in_local_day(date(2026, 11, 29)) == 96

    def test_the_day_the_clocks_go_forward_has_92_periods(self):
        assert day_ahead.periods_in_local_day(date(2026, 3, 29)) == 92

    def test_the_day_the_clocks_go_back_has_100_periods(self):
        assert day_ahead.periods_in_local_day(date(2026, 10, 25)) == 100

    def test_a_local_day_starts_at_local_midnight_in_utc(self):
        start, end = day_ahead.local_day_bounds_utc(date(2026, 11, 29))

        assert start == datetime(2026, 11, 28, 23, 0)
        assert end == datetime(2026, 11, 29, 23, 0)


class TestFetching:
    def test_each_period_is_stored_at_its_utc_start_with_its_price(self, monkeypatch):
        # 1795820400 is 2026-11-28 00:00 local time, which is 2026-11-27 23:00 UTC.
        monkeypatch.setattr(day_ahead.requests, "get", lambda url, params, timeout: FakeResponse(
            energy_charts([1795820400, 1795821300], [199.97, 189.0])
        ))

        prices = day_ahead.fetch_prices(date(2026, 11, 28), date(2026, 11, 29))

        assert prices == [(datetime(2026, 11, 27, 23, 0), 199.97), (datetime(2026, 11, 27, 23, 15), 189.0)]

    def test_the_request_asks_for_the_dutch_zone_and_both_days(self, monkeypatch):
        requested = {}

        def fake_get(url, params, timeout):
            requested.update(url=url, params=params)
            return FakeResponse(energy_charts([], []))

        monkeypatch.setattr(day_ahead.requests, "get", fake_get)

        day_ahead.fetch_prices(date(2026, 11, 28), date(2026, 11, 29))

        assert requested["params"] == {"bzn": "NL", "start": "2026-11-28", "end": "2026-11-29"}

    def test_a_missing_price_is_skipped(self, monkeypatch):
        monkeypatch.setattr(day_ahead.requests, "get", lambda url, params, timeout: FakeResponse(
            energy_charts([1795820400, 1795821300], [None, 50.0])
        ))

        assert day_ahead.fetch_prices(date(2026, 11, 28), date(2026, 11, 29)) == [(datetime(2026, 11, 27, 23, 15), 50.0)]

    def test_another_unit_than_eur_per_mwh_is_refused(self, monkeypatch):
        monkeypatch.setattr(day_ahead.requests, "get", lambda url, params, timeout: FakeResponse(
            energy_charts([1795820400], [0.2], unit="EUR / kWh")
        ))

        with pytest.raises(ValueError):
            day_ahead.fetch_prices(date(2026, 11, 28), date(2026, 11, 29))


class TestStoring:
    def test_each_period_is_stored_once(self, db):
        prices = periods_of_day(date(2026, 11, 29))

        assert day_ahead.store_prices(db, prices) == 96
        assert day_ahead.store_prices(db, prices) == 0
        assert db.query(DayAheadPrice).count() == 96

    def test_a_stored_period_is_not_changed_by_a_later_retrieval(self, db):
        start = datetime(2026, 11, 27, 23, 0)
        day_ahead.store_prices(db, [(start, 100.0)])

        day_ahead.store_prices(db, [(start, 500.0)])

        assert db.query(DayAheadPrice).one().price_eur_mwh == 100.0

    def test_the_market_price_is_stored_as_published_without_markup_or_tax(self, db):
        day_ahead.store_prices(db, [(datetime(2026, 11, 27, 23, 0), 150.0)])

        row = db.query(DayAheadPrice).one()
        assert (row.starts_at, row.price_eur_mwh) == (datetime(2026, 11, 27, 23, 0), 150.0)

    def test_a_negative_market_price_is_stored(self, db):
        day_ahead.store_prices(db, [(datetime(2026, 11, 27, 23, 0), -20.0)])

        assert db.query(DayAheadPrice).one().price_eur_mwh == -20.0


class TestCompleteness:
    @pytest.fixture
    def use_test_database(self, session_factory, monkeypatch):
        monkeypatch.setattr(day_ahead, "SessionLocal", session_factory)

    def test_a_day_is_complete_when_all_its_periods_are_stored(self, db, use_test_database):
        day_ahead.store_prices(db, periods_of_day(date(2026, 11, 29)))

        assert day_ahead.is_complete(date(2026, 11, 29))
        assert not day_ahead.is_complete(date(2026, 11, 30))

    def test_a_day_with_a_missing_period_is_not_complete(self, db, use_test_database):
        day_ahead.store_prices(db, periods_of_day(date(2026, 11, 29))[:-1])

        assert not day_ahead.is_complete(date(2026, 11, 29))


class TestRetrieval:
    @pytest.fixture
    def fetched(self, session_factory, monkeypatch):
        """Records which days are fetched; every fetch returns the periods of the last day asked for."""
        monkeypatch.setattr(day_ahead, "SessionLocal", session_factory)
        calls = []

        def fake_fetch(first_day, last_day):
            calls.append((first_day, last_day))
            return periods_of_day(last_day)

        monkeypatch.setattr(day_ahead, "fetch_prices", fake_fetch)
        return calls

    def test_before_the_publication_only_missing_prices_of_today_are_fetched(self, fetched, db):
        # Today is stored already: nothing is fetched before tomorrow's prices are published at 14:00.
        day_ahead.store_prices(db, periods_of_day(date(2026, 11, 29)))

        day_ahead.retrieve_missing_prices(datetime(2026, 11, 29, 13, 0, tzinfo=LOCAL_TIMEZONE))

        assert fetched == []

    def test_after_the_publication_tomorrows_prices_are_fetched(self, fetched, db):
        day_ahead.store_prices(db, periods_of_day(date(2026, 11, 29)))

        day_ahead.retrieve_missing_prices(datetime(2026, 11, 29, 14, 30, tzinfo=LOCAL_TIMEZONE))

        assert fetched == [(date(2026, 11, 30), date(2026, 11, 30))]

    def test_missing_prices_of_today_are_fetched_at_startup(self, fetched):
        day_ahead.retrieve_missing_prices(datetime(2026, 11, 29, 9, 0, tzinfo=LOCAL_TIMEZONE))

        assert fetched == [(date(2026, 11, 29), date(2026, 11, 29))]


class TestSchedule:
    def test_before_the_publication_the_next_check_is_at_fourteen_hundred(self):
        now = datetime(2026, 11, 29, 9, 0, tzinfo=LOCAL_TIMEZONE)

        assert day_ahead.next_check_at(now, tomorrow_complete=False) == datetime(2026, 11, 29, 14, 0, tzinfo=LOCAL_TIMEZONE)

    def test_while_tomorrows_prices_are_missing_it_retries_every_half_hour(self):
        now = datetime(2026, 11, 29, 14, 10, tzinfo=LOCAL_TIMEZONE)

        assert day_ahead.next_check_at(now, tomorrow_complete=False) == now + timedelta(minutes=30)

    def test_once_tomorrows_prices_are_stored_the_next_check_is_at_fourteen_hundred_the_next_day(self):
        now = datetime(2026, 11, 29, 14, 10, tzinfo=LOCAL_TIMEZONE)

        assert day_ahead.next_check_at(now, tomorrow_complete=True) == datetime(2026, 11, 30, 14, 0, tzinfo=LOCAL_TIMEZONE)


class TestQuarterHour:
    def test_the_start_of_the_period_that_contains_a_moment(self):
        assert day_ahead.quarter_hour_start(datetime(2026, 11, 29, 10, 44, 59, 5)) == datetime(2026, 11, 29, 10, 30)
