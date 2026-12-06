"""Whether the signed-in resident is charging, and the price of the strategy that is in force."""
from datetime import date, datetime, timedelta

from models import DayAheadPrice
from pricing import all_in_price_eur_kwh
from routes.charging_now import CHARGING_WINDOW, rate_now
from tariff import local_today


def quarter_hour_now() -> datetime:
    now = datetime.utcnow()
    return now.replace(minute=now.minute // 15 * 15, second=0, microsecond=0)


def test_needs_a_login(client):
    assert client.get("/charging-now").status_code == 401


def test_a_resident_without_a_session_is_not_charging_and_pays_the_tariff(user):
    body = user.get("/charging-now").json()

    assert body["charging"] is False
    assert body["price_type"] == "normaal_dal"
    assert body["tariff"] in ("normaal", "dal")
    # The migrations start with 0.30 normaal and 0.29 dal.
    assert body["rate_eur_kwh"] == (0.30 if body["tariff"] == "normaal" else 0.29)


def test_a_measurement_from_the_last_two_minutes_means_the_resident_is_charging(user, me, make_card, make_transaction):
    make_transaction(make_card(me), logs=[(0, 7.0, 1.0)], started=datetime.utcnow() - timedelta(minutes=1))

    assert user.get("/charging-now").json()["charging"] is True


def test_a_session_that_just_started_and_has_no_measurement_yet_counts_as_charging(user, me, make_card, make_transaction):
    make_transaction(make_card(me), logs=(), started=datetime.utcnow(), final_energy_kwh=None)

    assert user.get("/charging-now").json()["charging"] is True


def test_a_session_that_went_quiet_is_not_charging_anymore(user, me, make_card, make_transaction):
    make_transaction(make_card(me), logs=[(0, 7.0, 1.0)], started=datetime.utcnow() - CHARGING_WINDOW - timedelta(minutes=1))

    assert user.get("/charging-now").json()["charging"] is False


def test_someone_elses_session_does_not_count(user, make_resident, make_card, make_transaction):
    other = make_resident(email="other@example.com")
    make_transaction(make_card(other, rfid="04DDEEFF"), logs=[(0, 7.0, 1.0)], started=datetime.utcnow())

    assert user.get("/charging-now").json()["charging"] is False


def test_the_day_ahead_strategy_uses_the_price_of_the_current_period(user, db, use_strategy):
    use_strategy("day_ahead_15min")
    user.put("/energy-price", json={
        "energy_target_kwh": 0, "deadline_time": "07:00",
        "markup_eur_kwh": 0.02, "energy_tax_eur_kwh": 0.10, "vat_percent": 21,
    })
    db.add(DayAheadPrice(starts_at=quarter_hour_now(), price_eur_mwh=150))
    db.commit()

    body = user.get("/charging-now").json()

    assert body["price_type"] == "day_ahead_15min"
    assert body["tariff"] is None
    assert body["rate_eur_kwh"] == all_in_price_eur_kwh(150, 0.02, 0.10, 21)


def test_the_day_ahead_rate_is_unknown_until_the_current_period_is_stored(user, use_strategy):
    use_strategy("day_ahead_15min")
    user.put("/energy-price", json={
        "energy_target_kwh": 0, "deadline_time": "07:00",
        "markup_eur_kwh": 0, "energy_tax_eur_kwh": 0, "vat_percent": 21,
    })

    body = user.get("/charging-now").json()

    assert body["price_type"] == "day_ahead_15min"
    assert body["rate_eur_kwh"] is None


def test_a_scheduled_switch_does_not_change_the_rate_until_its_day(user, use_strategy, db):
    use_strategy("day_ahead_15min", start=local_today() + timedelta(days=1))
    db.add(DayAheadPrice(starts_at=quarter_hour_now(), price_eur_mwh=150))
    db.commit()

    body = user.get("/charging-now").json()

    assert body["price_type"] == "normaal_dal"
    assert body["tariff"] in ("normaal", "dal")


def test_the_rate_follows_the_strategy_in_force_on_the_day_of_the_moment(db, use_strategy):
    use_strategy("day_ahead_15min", start=date(2026, 12, 10))
    moment = datetime(2026, 12, 10, 12, 0)  # a Thursday, 13:00 Dutch time
    db.add(DayAheadPrice(starts_at=moment, price_eur_mwh=150))
    db.commit()

    before = rate_now(db, moment - timedelta(days=1))
    on_the_day = rate_now(db, moment)

    assert before == ("normaal_dal", 0.30, "normaal")
    assert on_the_day[0] == "day_ahead_15min"
    assert on_the_day[1] == all_in_price_eur_kwh(150, 0, 0, 21)