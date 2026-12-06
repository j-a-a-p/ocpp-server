"""The daily retrieval of the day-ahead prices: periods of 15 minutes, storage, completeness and the schedule.

Energy-Charts is never reached: the HTTP call is replaced by a fake response.
"""
from datetime import date, datetime, timedelta, timezone

import pytest
import requests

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

    def test_an_hourly_price_covers_the_four_periods_of_that_hour(self, monkeypatch):
        # Until 2025-10-01 the market priced per hour. 1753912800 is 2025-07-31 00:00 local time (2025-07-30 22:00 UTC).
        monkeypatch.setattr(day_ahead.requests, "get", lambda url, params, timeout: FakeResponse(
            energy_charts([1753912800, 1753916400], [89.47, 83.48])
        ))

        prices = day_ahead.fetch_prices(date(2025, 7, 31), date(2025, 7, 31))

        assert prices == [(datetime(2025, 7, 30, 22, 0) + timedelta(minutes=15 * index), 89.47 if index < 4 else 83.48) for index in range(8)]

    def test_a_day_of_hourly_prices_is_complete(self, monkeypatch, db):
        start, _ = day_ahead.local_day_bounds_utc(date(2025, 7, 31))
        first_stamp = int(start.replace(tzinfo=timezone.utc).timestamp())
        stamps = [first_stamp + 3600 * hour for hour in range(24)]
        monkeypatch.setattr(day_ahead.requests, "get", lambda url, params, timeout: FakeResponse(energy_charts(stamps, [50.0] * 24)))

        day_ahead.store_prices(db, day_ahead.fetch_prices(date(2025, 7, 31), date(2025, 7, 31)))

        assert day_ahead.days_without_prices(db, date(2025, 7, 31), date(2025, 7, 31)) == []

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


class TestBackfill:
    """The prices of the days since the first charge are retrieved when they were never stored."""

    @pytest.fixture
    def fetched(self, session_factory, monkeypatch):
        """Records which day ranges are fetched; every fetch returns all periods of the days asked for."""
        monkeypatch.setattr(day_ahead, "SessionLocal", session_factory)
        calls = []

        def fake_fetch(first_day, last_day):
            calls.append((first_day, last_day))
            days = (first_day + timedelta(days=offset) for offset in range((last_day - first_day).days + 1))
            return [period for day in days for period in periods_of_day(day)]

        monkeypatch.setattr(day_ahead, "fetch_prices", fake_fetch)
        return calls

    @pytest.fixture(autouse=True)
    def waits(self, monkeypatch):
        """The pauses, recorded instead of waited."""
        waited = []
        monkeypatch.setattr(day_ahead, "sleep", waited.append)
        return waited

    @pytest.fixture
    def charge(self, make_resident, make_card, make_transaction):
        """Puts a charge at a UTC moment, with one power log, in the database."""
        card = make_card(make_resident())

        def charge(db, started: datetime):
            make_transaction(card, logs=[(0, 7.0, 1.0)], started=started)

        return charge

    def test_the_first_charge_day_is_the_local_day_of_the_oldest_power_log(self, charge, db):
        charge(db, datetime(2026, 11, 20, 23, 30))  # 00:30 on the 21st in the Netherlands
        charge(db, datetime(2026, 12, 1, 12, 0))

        assert day_ahead.first_charge_day(db) == date(2026, 11, 21)

    def test_without_charges_there_is_no_first_charge_day(self, db):
        assert day_ahead.first_charge_day(db) is None

    def test_all_days_from_the_first_charge_until_today_are_retrieved(self, fetched, charge, db):
        charge(db, datetime(2026, 11, 20, 12, 0))

        added = day_ahead.backfill_history(date(2026, 11, 29))

        assert fetched == [(date(2026, 11, 20), date(2026, 11, 29))]
        assert added == 10 * 96
        assert day_ahead.days_without_prices(db, date(2026, 11, 20), date(2026, 11, 29)) == []

    def test_only_the_days_that_are_missing_are_retrieved(self, fetched, charge, db):
        charge(db, datetime(2026, 11, 20, 12, 0))
        for day in (date(2026, 11, 20), date(2026, 11, 21), date(2026, 11, 24)):
            day_ahead.store_prices(db, periods_of_day(day))

        day_ahead.backfill_history(date(2026, 11, 25))

        assert fetched == [(date(2026, 11, 22), date(2026, 11, 23)), (date(2026, 11, 25), date(2026, 11, 25))]

    def test_a_day_with_a_missing_period_is_retrieved_again(self, fetched, charge, db):
        charge(db, datetime(2026, 11, 20, 12, 0))
        day_ahead.store_prices(db, periods_of_day(date(2026, 11, 20))[:-1])

        day_ahead.backfill_history(date(2026, 11, 20))

        assert fetched == [(date(2026, 11, 20), date(2026, 11, 20))]
        assert db.query(DayAheadPrice).count() == 96

    def test_nothing_is_retrieved_when_every_day_is_stored(self, fetched, charge, db):
        charge(db, datetime(2026, 11, 20, 12, 0))
        for day in (date(2026, 11, 20), date(2026, 11, 21)):
            day_ahead.store_prices(db, periods_of_day(day))

        assert day_ahead.backfill_history(date(2026, 11, 21)) == 0
        assert fetched == []

    def test_nothing_is_retrieved_without_charges(self, fetched):
        assert day_ahead.backfill_history(date(2026, 11, 21)) == 0
        assert fetched == []

    def test_a_long_history_is_retrieved_in_ranges_of_at_most_31_days(self, fetched, charge, db):
        charge(db, datetime(2026, 9, 30, 12, 0))

        day_ahead.backfill_history(date(2026, 11, 29))

        assert fetched == [
            (date(2026, 9, 30), date(2026, 10, 30)),
            (date(2026, 10, 31), date(2026, 11, 29)),
        ]

    def test_a_range_that_fails_does_not_stop_the_others(self, session_factory, monkeypatch, charge, db):
        monkeypatch.setattr(day_ahead, "SessionLocal", session_factory)
        charge(db, datetime(2026, 9, 30, 12, 0))

        def fetch(first_day, last_day):
            if first_day == date(2026, 9, 30):
                raise ConnectionError("Energy-Charts is down")
            return periods_of_day(last_day)

        monkeypatch.setattr(day_ahead, "fetch_prices", fetch)

        added = day_ahead.backfill_history(date(2026, 11, 29))

        assert added == 96
        assert not day_ahead.is_complete(date(2026, 9, 30))

    def test_there_is_a_pause_between_the_ranges_but_not_before_the_first(self, fetched, charge, db, waits):
        charge(db, datetime(2026, 9, 30, 12, 0))

        day_ahead.backfill_history(date(2026, 11, 29))

        assert len(fetched) == 2
        assert waits == [day_ahead.BACKFILL_PAUSE_SECONDS]

    def test_a_refusal_for_asking_too_often_is_waited_out(self, session_factory, monkeypatch, charge, db, waits):
        monkeypatch.setattr(day_ahead, "SessionLocal", session_factory)
        charge(db, datetime(2026, 11, 20, 12, 0))
        attempts = []

        def fetch(first_day, last_day):
            attempts.append((first_day, last_day))
            if len(attempts) <= 2:
                response = requests.Response()
                response.status_code = 429
                raise requests.HTTPError("429 Too Many Requests", response=response)
            return periods_of_day(last_day)

        monkeypatch.setattr(day_ahead, "fetch_prices", fetch)

        added = day_ahead.backfill_history(date(2026, 11, 20))

        assert added == 96
        assert len(attempts) == 3
        assert waits == [day_ahead.RATE_LIMIT_WAIT_SECONDS, 2 * day_ahead.RATE_LIMIT_WAIT_SECONDS]

    def test_it_gives_up_on_a_range_that_stays_refused_and_does_not_try_for_ever(self, session_factory, monkeypatch, charge, db, waits):
        monkeypatch.setattr(day_ahead, "SessionLocal", session_factory)
        charge(db, datetime(2026, 11, 20, 12, 0))
        attempts = []

        def fetch(first_day, last_day):
            attempts.append(1)
            response = requests.Response()
            response.status_code = 429
            raise requests.HTTPError("429 Too Many Requests", response=response)

        monkeypatch.setattr(day_ahead, "fetch_prices", fetch)

        assert day_ahead.backfill_history(date(2026, 11, 20)) == 0
        assert len(attempts) == day_ahead.RATE_LIMIT_RETRIES + 1

    def test_days_the_market_has_no_prices_of_are_a_warning_not_an_error(self, session_factory, monkeypatch, charge, db, waits, caplog):
        monkeypatch.setattr(day_ahead, "SessionLocal", session_factory)
        charge(db, datetime(2026, 11, 20, 12, 0))

        def fetch(first_day, last_day):
            response = requests.Response()
            response.status_code = 404
            raise requests.HTTPError("404 Not Found", response=response)

        monkeypatch.setattr(day_ahead, "fetch_prices", fetch)

        assert day_ahead.backfill_history(date(2026, 11, 20)) == 0

        assert [record.levelname for record in caplog.records if record.name == "day_ahead"] == ["WARNING"]
        assert waits == []

    def test_another_error_is_not_retried(self, session_factory, monkeypatch, charge, db, waits):
        monkeypatch.setattr(day_ahead, "SessionLocal", session_factory)
        charge(db, datetime(2026, 11, 20, 12, 0))
        attempts = []

        def fetch(first_day, last_day):
            attempts.append(1)
            response = requests.Response()
            response.status_code = 500
            raise requests.HTTPError("500", response=response)

        monkeypatch.setattr(day_ahead, "fetch_prices", fetch)

        day_ahead.backfill_history(date(2026, 11, 20))

        assert len(attempts) == 1
        assert waits == []

    def test_the_ranges_are_made_of_consecutive_days(self):
        days = [date(2026, 11, 1), date(2026, 11, 2), date(2026, 11, 5), date(2026, 11, 6), date(2026, 11, 7)]

        assert day_ahead.day_ranges(days) == [(date(2026, 11, 1), date(2026, 11, 2)), (date(2026, 11, 5), date(2026, 11, 7))]
        assert day_ahead.day_ranges(days, max_days=2) == [
            (date(2026, 11, 1), date(2026, 11, 2)), (date(2026, 11, 5), date(2026, 11, 6)), (date(2026, 11, 7), date(2026, 11, 7)),
        ]
        assert day_ahead.day_ranges([]) == []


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
