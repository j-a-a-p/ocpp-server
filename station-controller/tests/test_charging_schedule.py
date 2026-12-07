"""The power schedule sent to a charger for the resident who started the charge."""
import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import text

from charge_point import ChargePoint
from charging_schedule import (
    FULL_SUN_W_M2, LOCAL_TIMEZONE, SUNSHINE, profile_for_rfid, sunshine_tx_profile, tx_profile,
)
from models import ChargeTransaction, ChargeTransactionProfile, ChargingProfile, SunshineHour

# A fixed moment, so the stored forecast lines up with the hour that the controller looks at.
NOW = datetime(2026, 6, 15, 10, 20, tzinfo=timezone.utc)
THIS_HOUR = datetime(2026, 6, 15, 10, 0)


@pytest.fixture
def cp(meter_file):
    return ChargePoint("CP1", websocket=None)


def choose(db, name: str):
    """The resident picks the factory profile with this name."""
    profile = db.query(ChargingProfile).filter(ChargingProfile.name == name).one()
    db.execute(text("UPDATE residents SET charging_profile_id = :profile_id"), {"profile_id": profile.id})
    db.commit()
    return profile


def store_forecast(db, watts_per_m2: list[float], first: datetime | None = None):
    """Stores the sun's power (W/m²) of consecutive hours, from the current hour unless told otherwise."""
    first = first or datetime.now(timezone.utc).replace(tzinfo=None, minute=0, second=0, microsecond=0)
    for index, watts in enumerate(watts_per_m2):
        db.add(SunshineHour(starts_at=first + timedelta(hours=index), irradiance_w_m2=watts))
    db.commit()


def limits_of(payload) -> list:
    return [period["limit"] for period in payload["chargingSchedule"]["chargingSchedulePeriod"]]


def periods_of(payload) -> list:
    return [period["startPeriod"] for period in payload["chargingSchedule"]["chargingSchedulePeriod"]]


class TestTheDailySchedule:
    def test_half_power_pauses_from_sixteen_hundred_until_twenty_two(self):
        moment = datetime(2026, 6, 15, 12, 0, tzinfo=LOCAL_TIMEZONE)

        payload = tx_profile(1, 9, [(0, 11), (960, 0), (1320, 11)], moment)

        assert periods_of(payload) == [0, 16 * 3600, 22 * 3600]
        assert limits_of(payload) == [11000, 0, 11000]
        assert payload["chargingSchedule"]["duration"] == 24 * 3600
        assert payload["transactionId"] == 9
        assert payload["chargingProfilePurpose"] == "TxProfile"
        assert payload["chargingProfileKind"] == "Recurring"
        assert payload["recurrencyKind"] == "Daily"
        assert payload["chargingSchedule"]["chargingRateUnit"] == "W"

    def test_the_spring_forward_day_is_an_hour_shorter(self):
        # 29 March 2026, clocks go forward at 02:00. 16:00 is 15 hours after midnight.
        moment = datetime(2026, 3, 29, 12, 0, tzinfo=LOCAL_TIMEZONE)

        payload = tx_profile(1, 9, [(0, 11), (960, 0), (1320, 11)], moment)

        assert periods_of(payload) == [0, 15 * 3600, 21 * 3600]
        assert payload["chargingSchedule"]["duration"] == 23 * 3600

    def test_the_fall_back_day_is_an_hour_longer(self):
        # 25 October 2026, clocks go back at 03:00. 16:00 is 17 hours after midnight.
        moment = datetime(2026, 10, 25, 12, 0, tzinfo=LOCAL_TIMEZONE)

        payload = tx_profile(1, 9, [(0, 11), (960, 0), (1320, 11)], moment)

        assert periods_of(payload) == [0, 17 * 3600, 23 * 3600]
        assert payload["chargingSchedule"]["duration"] == 25 * 3600


class TestApplyingTheResidentsProfile:
    async def test_a_charge_starts_on_the_standard_profile(self, cp, resident_with_card):
        sent = []

        async def capture(request):
            sent.append(request)
            return SimpleNamespace(status="Accepted")

        cp.call = capture
        await cp.apply_resident_profile(1, 42, "04AABBCC")

        assert limits_of(sent[0].cs_charging_profiles) == [11000, 0, 11000]
        assert sent[0].connector_id == 1
        assert sent[0].cs_charging_profiles["transactionId"] == 42

    async def test_the_same_profile_is_not_sent_twice(self, cp, resident_with_card):
        sent = []

        async def capture(request):
            sent.append(request)
            return SimpleNamespace(status="Accepted")

        cp.call = capture
        await cp.apply_resident_profile(1, 42, "04AABBCC")
        await cp.apply_resident_profile(1, 42, "04AABBCC")

        assert len(sent) == 1

    async def test_boost_is_full_power(self, cp, resident_with_card, db):
        choose(db, "boost")
        sent = []

        async def capture(request):
            sent.append(request)
            return SimpleNamespace(status="Accepted")

        cp.call = capture
        await cp.apply_resident_profile(1, 42, " 04aabbcc ")

        assert limits_of(sent[0].cs_charging_profiles) == [22000]

    async def test_starting_a_charge_sends_the_profile_after_the_answer(self, cp, resident_with_card, monkeypatch):
        applied = []

        async def capture(connector_id, transaction_id, rfid=None):
            applied.append((connector_id, transaction_id, rfid))

        monkeypatch.setattr(cp, "apply_resident_profile", capture)
        result = await cp.on_start_transaction(connector_id=1, id_tag="04AABBCC", meter_start=0, timestamp="t")
        await asyncio.sleep(0)

        assert applied == [(1, result.transaction_id, "04AABBCC")]


# A clear midday, half of that, and no sun.
FULL = FULL_SUN_W_M2
HALF = FULL_SUN_W_M2 / 2
DARK = 0


class TestChoosingTheSunshineProfile:
    def test_the_forecast_is_the_suns_power_of_each_hour(self, db, resident_with_card):
        choose(db, "sunshine")
        store_forecast(db, [FULL, HALF, DARK, FULL * 2], THIS_HOUR)

        chosen = profile_for_rfid("04AABBCC", NOW)

        assert chosen.kind == SUNSHINE
        assert [watts for _, watts in chosen.sunny_hours] == [FULL, HALF, DARK, FULL * 2]
        assert chosen.periods == [(0, 22)]

    def test_a_forecast_that_does_not_cover_the_current_hour_is_not_used(self, db, resident_with_card):
        choose(db, "sunshine")
        # 08:00 and 09:00 are in the past at 10:20.
        store_forecast(db, [FULL, FULL], datetime(2026, 6, 15, 8, 0))

        chosen = profile_for_rfid("04AABBCC", NOW)

        assert chosen.kind != SUNSHINE

    def test_the_forecast_stops_at_a_missing_hour(self, db, resident_with_card):
        choose(db, "sunshine")
        store_forecast(db, [FULL, DARK], THIS_HOUR)
        store_forecast(db, [FULL], datetime(2026, 6, 15, 14, 0))

        chosen = profile_for_rfid("04AABBCC", NOW)

        assert len(chosen.sunny_hours) == 2

    def test_without_a_forecast_the_default_profile_is_used(self, db, resident_with_card):
        choose(db, "sunshine")

        chosen = profile_for_rfid("04AABBCC", NOW)

        assert chosen.kind != SUNSHINE
        assert chosen.periods == [(0, 11), (960, 0), (1320, 11)]

    def test_another_profile_ignores_the_forecast(self, db, resident_with_card):
        choose(db, "boost")
        store_forecast(db, [FULL], THIS_HOUR)

        chosen = profile_for_rfid("04AABBCC", NOW)

        assert chosen.kind != SUNSHINE
        assert chosen.periods == [(0, 22)]


class TestTheSunshineTxProfile:
    def test_the_power_follows_the_sun_and_a_clear_midday_is_full_power(self):
        # 10:00 dim, 11:00 half, 12:00 a clear noon, 13:00 stronger than full sun (still the limit).
        hours = [
            (datetime(2026, 6, 15, 10), 0),
            (datetime(2026, 6, 15, 11), HALF),
            (datetime(2026, 6, 15, 12), FULL),
            (datetime(2026, 6, 15, 13), FULL * 2),
        ]

        payload = sunshine_tx_profile(3, 9, 22, hours)

        assert periods_of(payload) == [0, 1 * 3600, 2 * 3600]
        assert limits_of(payload) == [0, 11000, 22000]
        assert payload["chargingSchedule"]["duration"] == 4 * 3600
        assert payload["chargingSchedule"]["startSchedule"] == "2026-06-15T10:00:00+00:00"
        assert payload["chargingProfileKind"] == "Absolute"
        assert payload["chargingProfilePurpose"] == "TxProfile"
        assert payload["transactionId"] == 9
        assert "recurrencyKind" not in payload

    def test_a_quarter_of_the_sun_is_a_quarter_of_the_power(self):
        payload = sunshine_tx_profile(3, 9, 22, [(datetime(2026, 6, 15, 9), FULL / 4)])

        assert limits_of(payload) == [5500]

    def test_a_forecast_without_sun_is_one_period_of_zero(self):
        hours = [(datetime(2026, 6, 15, 10), 0), (datetime(2026, 6, 15, 11), 0)]

        payload = sunshine_tx_profile(3, 9, 22, hours)

        assert periods_of(payload) == [0]
        assert limits_of(payload) == [0]


class TestApplyingTheSunshineProfile:
    async def test_the_charger_gets_the_sunny_hours(self, cp, db, resident_with_card):
        choose(db, "sunshine")
        store_forecast(db, [FULL, DARK, HALF])
        sent = []

        async def capture(request):
            sent.append(request)
            return SimpleNamespace(status="Accepted")

        cp.call = capture
        await cp.apply_resident_profile(1, 42, "04AABBCC")

        payload = sent[0].cs_charging_profiles
        assert limits_of(payload) == [22000, 0, 11000]
        assert payload["chargingProfileKind"] == "Absolute"

    async def test_the_same_forecast_is_not_sent_twice(self, cp, db, resident_with_card):
        choose(db, "sunshine")
        store_forecast(db, [FULL, DARK, HALF])
        sent = []

        async def capture(request):
            sent.append(request)
            return SimpleNamespace(status="Accepted")

        cp.call = capture
        await cp.apply_resident_profile(1, 42, "04AABBCC")
        await cp.apply_resident_profile(1, 42, "04AABBCC")

        assert len(sent) == 1

    async def test_a_changed_forecast_is_sent_again(self, cp, db, resident_with_card):
        choose(db, "sunshine")
        store_forecast(db, [FULL, DARK, HALF])
        sent = []

        async def capture(request):
            sent.append(request)
            return SimpleNamespace(status="Accepted")

        cp.call = capture
        await cp.apply_resident_profile(1, 42, "04AABBCC")
        db.query(SunshineHour).delete()
        db.commit()
        store_forecast(db, [DARK, DARK, FULL])
        await cp.apply_resident_profile(1, 42, "04AABBCC")

        assert len(sent) == 2
        assert limits_of(sent[1].cs_charging_profiles) == [0, 22000]


def start_charge(db) -> int:
    """A charge of the card 04AABBCC, as StartTransaction stores it."""
    transaction = ChargeTransaction(station_id="CP1", rfid="04AABBCC")
    db.add(transaction)
    db.commit()
    return transaction.id


def profiles_of(db, transaction_id: int) -> list[str]:
    rows = (
        db.query(ChargingProfile.name)
        .join(ChargeTransactionProfile, ChargeTransactionProfile.charging_profile_id == ChargingProfile.id)
        .filter(ChargeTransactionProfile.charge_transaction_id == transaction_id)
        .order_by(ChargeTransactionProfile.id)
        .all()
    )
    return [name for (name,) in rows]


class TestRecordingTheProfilesOfACharge:
    async def apply(self, cp, transaction_id, rfid=None):
        async def capture(request):
            return SimpleNamespace(status="Accepted")

        cp.call = capture
        await cp.apply_resident_profile(1, transaction_id, rfid)

    async def test_the_starting_profile_is_recorded(self, cp, db, resident_with_card):
        transaction_id = start_charge(db)

        await self.apply(cp, transaction_id, "04AABBCC")

        assert profiles_of(db, transaction_id) == ["standard"]

    async def test_the_profile_the_resident_chose_is_the_starting_profile(self, cp, db, resident_with_card):
        choose(db, "boost")
        transaction_id = start_charge(db)

        await self.apply(cp, transaction_id, "04AABBCC")

        assert profiles_of(db, transaction_id) == ["boost"]

    async def test_a_switch_during_the_charge_is_added_after_the_starting_profile(self, cp, db, resident_with_card):
        transaction_id = start_charge(db)
        await self.apply(cp, transaction_id, "04AABBCC")

        choose(db, "boost")
        await self.apply(cp, transaction_id)

        assert profiles_of(db, transaction_id) == ["standard", "boost"]

    async def test_the_same_profile_is_not_recorded_twice(self, cp, db, resident_with_card):
        transaction_id = start_charge(db)

        await self.apply(cp, transaction_id, "04AABBCC")
        await self.apply(cp, transaction_id)
        await self.apply(cp, transaction_id)

        assert profiles_of(db, transaction_id) == ["standard"]

    async def test_the_hourly_resend_of_the_sunshine_forecast_is_not_a_switch(self, cp, db, resident_with_card):
        choose(db, "sunshine")
        store_forecast(db, [FULL, HALF, DARK])
        transaction_id = start_charge(db)
        await self.apply(cp, transaction_id, "04AABBCC")

        db.query(SunshineHour).delete()
        db.commit()
        store_forecast(db, [HALF, HALF, DARK])
        await self.apply(cp, transaction_id)

        assert profiles_of(db, transaction_id) == ["sunshine"]

    async def test_sunshine_without_a_forecast_records_the_default_profile_that_was_sent(self, cp, db, resident_with_card):
        choose(db, "sunshine")
        transaction_id = start_charge(db)

        await self.apply(cp, transaction_id, "04AABBCC")

        assert profiles_of(db, transaction_id) == ["standard"]

    async def test_switching_back_is_recorded_again(self, cp, db, resident_with_card):
        transaction_id = start_charge(db)
        await self.apply(cp, transaction_id, "04AABBCC")
        choose(db, "boost")
        await self.apply(cp, transaction_id)
        choose(db, "standard")
        await self.apply(cp, transaction_id)

        assert profiles_of(db, transaction_id) == ["standard", "boost", "standard"]

    async def test_a_charge_that_is_not_stored_records_nothing(self, cp, db, resident_with_card):
        await self.apply(cp, 9999, "04AABBCC")

        assert db.query(ChargeTransactionProfile).count() == 0
