"""The pricing strategies that management allows, and the schedule that says from which day each one is in use.

Both strategies start enabled and the normaal and dal strategy is in use from 2000-01-01 (the migrations). A switch is
scheduled for tomorrow or later; the strategy in force on a day is the switch with the latest start day on or before it.
"""
from datetime import timedelta

from models import PricingStrategy, PricingStrategySchedule
from tariff import local_today

SETTINGS = {
    "energy_target_kwh": 0,
    "deadline_time": "07:00",
    "markup_eur_kwh": 0,
    "energy_tax_eur_kwh": 0,
    "vat_percent": 21,
}

NORMAAL_DAL = "normaal_dal"
DAY_AHEAD = "day_ahead_15min"


def day(offset: int) -> str:
    """A local date as the API takes it: `offset` days from today."""
    return (local_today() + timedelta(days=offset)).isoformat()


def enabled_of(user) -> dict:
    return {strategy["code"]: strategy["enabled"] for strategy in user.get("/pricing-strategies/").json()}


def schedule_of(user) -> list[tuple]:
    """(strategy, start date, status) of every switch, the latest start first."""
    return [(row["strategy"], row["start_date"], row["status"]) for row in user.get("/pricing-strategies/schedule").json()]


def schedule(user, strategy: str, start_date: str):
    return user.post("/pricing-strategies/schedule", json={"strategy": strategy, "start_date": start_date})


class TestSwitchingOnAndOff:
    def test_both_strategies_start_enabled_and_normaal_dal_is_in_use(self, user):
        response = user.get("/pricing-strategies/")

        assert response.status_code == 200
        assert [(s["code"], s["enabled"], s["in_use"], s["scheduled_from"]) for s in response.json()] == [
            (NORMAAL_DAL, True, True, None),
            (DAY_AHEAD, True, False, None),
        ]

    def test_a_manager_switches_a_strategy_off_and_on(self, user, db):
        off = user.put(f"/pricing-strategies/{DAY_AHEAD}", json={"enabled": False})

        assert off.status_code == 200
        assert off.json()["enabled"] is False
        assert enabled_of(user) == {NORMAAL_DAL: True, DAY_AHEAD: False}
        db.expire_all()
        assert db.get(PricingStrategy, DAY_AHEAD).enabled is False

        on = user.put(f"/pricing-strategies/{DAY_AHEAD}", json={"enabled": True})

        assert on.json()["enabled"] is True
        assert enabled_of(user) == {NORMAAL_DAL: True, DAY_AHEAD: True}

    def test_the_strategy_in_use_cannot_be_switched_off(self, user):
        response = user.put(f"/pricing-strategies/{NORMAAL_DAL}", json={"enabled": False})

        assert response.status_code == 409
        assert "in use" in response.json()["detail"]
        assert enabled_of(user)[NORMAAL_DAL] is True

    def test_a_strategy_that_a_switch_is_scheduled_to_cannot_be_switched_off(self, user):
        schedule(user, DAY_AHEAD, day(3))

        assert user.put(f"/pricing-strategies/{DAY_AHEAD}", json={"enabled": False}).status_code == 409

    def test_it_can_be_switched_off_after_the_scheduled_switch_is_cancelled(self, user):
        switch_id = schedule(user, DAY_AHEAD, day(3)).json()["id"]
        user.delete(f"/pricing-strategies/schedule/{switch_id}")

        assert user.put(f"/pricing-strategies/{DAY_AHEAD}", json={"enabled": False}).status_code == 200

    def test_the_strategy_in_use_follows_the_schedule(self, user, use_strategy):
        use_strategy(DAY_AHEAD, start=local_today())

        in_use = {s["code"]: s["in_use"] for s in user.get("/pricing-strategies/").json()}
        assert in_use == {NORMAAL_DAL: False, DAY_AHEAD: True}
        assert user.put(f"/pricing-strategies/{DAY_AHEAD}", json={"enabled": False}).status_code == 409
        # The strategy that was left is not in use anymore, so it can be switched off.
        assert user.put(f"/pricing-strategies/{NORMAAL_DAL}", json={"enabled": False}).status_code == 200

    def test_an_unknown_strategy_is_refused(self, user):
        assert user.put("/pricing-strategies/cheapest", json={"enabled": False}).status_code == 422


class TestTheSchedule:
    def test_it_starts_with_normaal_and_dal_in_force_from_2000(self, user):
        assert schedule_of(user) == [(NORMAAL_DAL, "2000-01-01", "current")]

    def test_a_manager_schedules_a_switch_from_a_day_on(self, user):
        response = schedule(user, DAY_AHEAD, day(3))

        assert response.status_code == 201
        assert response.json()["strategy"] == DAY_AHEAD
        assert response.json()["start_date"] == day(3)
        assert response.json()["status"] == "scheduled"
        assert schedule_of(user) == [(DAY_AHEAD, day(3), "scheduled"), (NORMAAL_DAL, "2000-01-01", "current")]

    def test_a_scheduled_switch_changes_nothing_until_its_day(self, user):
        schedule(user, DAY_AHEAD, day(3))

        strategies = {s["code"]: s for s in user.get("/pricing-strategies/").json()}
        assert strategies[NORMAAL_DAL]["in_use"] is True
        assert strategies[DAY_AHEAD]["in_use"] is False
        assert strategies[DAY_AHEAD]["scheduled_from"] == day(3)
        assert user.get("/energy-price").json()["price_type"] == NORMAAL_DAL

    def test_a_switch_that_has_started_is_the_current_one_and_the_one_before_it_is_past(self, user, use_strategy):
        use_strategy(DAY_AHEAD, start=local_today() - timedelta(days=5))
        use_strategy(NORMAAL_DAL, start=local_today() - timedelta(days=2))
        schedule(user, DAY_AHEAD, day(4))

        assert schedule_of(user) == [
            (DAY_AHEAD, day(4), "scheduled"),
            (NORMAAL_DAL, day(-2), "current"),
            (DAY_AHEAD, day(-5), "past"),
            (NORMAAL_DAL, "2000-01-01", "past"),
        ]

    def test_a_switch_that_starts_today_is_the_current_one(self, user, use_strategy):
        use_strategy(DAY_AHEAD, start=local_today())

        assert schedule_of(user) == [(DAY_AHEAD, day(0), "current"), (NORMAAL_DAL, "2000-01-01", "past")]
        assert user.get("/energy-price").json()["price_type"] == DAY_AHEAD

    def test_the_day_has_to_be_tomorrow_or_later(self, user):
        # Switching from today or from the past would price energy that was charged already in another way.
        for start in (day(0), day(-1), "2000-01-02"):
            response = schedule(user, DAY_AHEAD, start)

            assert response.status_code == 400, start
            assert "tomorrow" in response.json()["detail"]
        assert schedule_of(user) == [(NORMAAL_DAL, "2000-01-01", "current")]

    def test_tomorrow_is_allowed(self, user):
        assert schedule(user, DAY_AHEAD, day(1)).status_code == 201

    def test_a_strategy_that_is_switched_off_cannot_be_scheduled(self, user):
        user.put(f"/pricing-strategies/{DAY_AHEAD}", json={"enabled": False})

        response = schedule(user, DAY_AHEAD, day(3))

        assert response.status_code == 409
        assert "switched off" in response.json()["detail"]
        assert schedule_of(user) == [(NORMAAL_DAL, "2000-01-01", "current")]

    def test_a_switch_to_the_strategy_that_is_in_force_that_day_is_refused(self, user):
        response = schedule(user, NORMAAL_DAL, day(3))

        assert response.status_code == 409
        assert schedule_of(user) == [(NORMAAL_DAL, "2000-01-01", "current")]

    def test_the_strategy_before_the_day_counts_not_the_one_in_force_today(self, user):
        schedule(user, DAY_AHEAD, day(2))

        # From day 2 on day ahead is in force, so day ahead again on day 5 is nothing to switch to.
        assert schedule(user, DAY_AHEAD, day(5)).status_code == 409
        assert schedule(user, NORMAAL_DAL, day(5)).status_code == 201
        assert schedule_of(user) == [
            (NORMAAL_DAL, day(5), "scheduled"),
            (DAY_AHEAD, day(2), "scheduled"),
            (NORMAAL_DAL, "2000-01-01", "current"),
        ]

    def test_scheduling_the_same_switch_again_keeps_one_switch(self, user, db):
        first = schedule(user, DAY_AHEAD, day(3)).json()

        second = schedule(user, DAY_AHEAD, day(3))

        assert second.status_code == 201
        assert second.json()["id"] == first["id"]
        assert db.query(PricingStrategySchedule).count() == 2

    def test_a_date_is_needed(self, user):
        assert user.post("/pricing-strategies/schedule", json={"strategy": DAY_AHEAD}).status_code == 422
        assert user.post("/pricing-strategies/schedule", json={"strategy": DAY_AHEAD, "start_date": "tomorrow"}).status_code == 422

    def test_an_unknown_strategy_cannot_be_scheduled(self, user):
        assert schedule(user, "cheapest", day(3)).status_code == 422


class TestCancelling:
    def test_a_manager_cancels_a_scheduled_switch(self, user):
        switch_id = schedule(user, DAY_AHEAD, day(3)).json()["id"]

        response = user.delete(f"/pricing-strategies/schedule/{switch_id}")

        assert response.status_code == 204
        assert schedule_of(user) == [(NORMAAL_DAL, "2000-01-01", "current")]

    def test_a_switch_that_follows_a_cancelled_one_and_no_longer_changes_anything_is_dropped_too(self, user):
        first = schedule(user, DAY_AHEAD, day(3)).json()
        schedule(user, NORMAAL_DAL, day(6))

        user.delete(f"/pricing-strategies/schedule/{first['id']}")

        # Back to normaal and dal on day 6 is nothing to switch to anymore.
        assert schedule_of(user) == [(NORMAAL_DAL, "2000-01-01", "current")]

    def test_a_switch_that_still_changes_something_stays(self, user):
        schedule(user, DAY_AHEAD, day(3))
        later = schedule(user, NORMAAL_DAL, day(6)).json()

        user.delete(f"/pricing-strategies/schedule/{later['id']}")

        assert schedule_of(user) == [(DAY_AHEAD, day(3), "scheduled"), (NORMAAL_DAL, "2000-01-01", "current")]

    def test_a_switch_that_has_started_cannot_be_cancelled(self, user, use_strategy):
        started = use_strategy(DAY_AHEAD, start=local_today())

        response = user.delete(f"/pricing-strategies/schedule/{started.id}")

        assert response.status_code == 409
        assert user.get("/energy-price").json()["price_type"] == DAY_AHEAD

    def test_the_first_switch_cannot_be_cancelled(self, user):
        first = user.get("/pricing-strategies/schedule").json()[0]

        assert user.delete(f"/pricing-strategies/schedule/{first['id']}").status_code == 409

    def test_an_unknown_switch_is_not_found(self, user):
        assert user.delete("/pricing-strategies/schedule/999").status_code == 404


class TestTheEnergyPriceDoesNotChooseTheStrategy:
    def test_the_energy_price_shows_the_strategy_in_use_today(self, user, use_strategy):
        assert user.get("/energy-price").json()["price_type"] == NORMAAL_DAL

        use_strategy(DAY_AHEAD)

        assert user.get("/energy-price").json()["price_type"] == DAY_AHEAD

    def test_a_price_type_in_the_energy_price_is_ignored(self, user):
        response = user.put("/energy-price", json={**SETTINGS, "price_type": DAY_AHEAD, "markup_eur_kwh": 0.02})

        assert response.status_code == 200
        assert response.json()["price_type"] == NORMAAL_DAL
        assert user.get("/energy-price").json()["markup_eur_kwh"] == 0.02
        assert schedule_of(user) == [(NORMAAL_DAL, "2000-01-01", "current")]

    def test_the_other_settings_can_be_saved_while_a_strategy_is_off(self, user):
        user.put(f"/pricing-strategies/{DAY_AHEAD}", json={"enabled": False})

        response = user.put("/energy-price", json={**SETTINGS, "markup_eur_kwh": 0.02})

        assert response.status_code == 200


class TestAccess:
    def test_only_managers_read_or_change_the_strategies_and_the_schedule(self, client, login_as, make_resident):
        assert client.get("/pricing-strategies/").status_code == 401
        assert client.get("/pricing-strategies/schedule").status_code == 401

        anna = login_as(make_resident(email="anna@example.com", roles="resident"))

        assert anna.get("/pricing-strategies/").status_code == 403
        assert anna.put(f"/pricing-strategies/{NORMAAL_DAL}", json={"enabled": True}).status_code == 403
        assert anna.get("/pricing-strategies/schedule").status_code == 403
        assert schedule(anna, DAY_AHEAD, day(3)).status_code == 403
        assert anna.delete("/pricing-strategies/schedule/1").status_code == 403
