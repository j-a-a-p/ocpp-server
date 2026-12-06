"""The pricing strategies that management allows: both start on, a manager switches them, the one in use stays on."""
from models import PricingStrategy

SETTINGS = {
    "price_type": "normaal_dal",
    "energy_target_kwh": 0,
    "deadline_time": "07:00",
    "markup_eur_kwh": 0,
    "energy_tax_eur_kwh": 0,
    "vat_percent": 21,
}


def enabled_of(user) -> dict:
    return {strategy["code"]: strategy["enabled"] for strategy in user.get("/pricing-strategies/").json()}


def test_both_strategies_start_enabled_and_normaal_dal_is_in_use(user):
    response = user.get("/pricing-strategies/")

    assert response.status_code == 200
    assert [(s["code"], s["enabled"], s["in_use"]) for s in response.json()] == [
        ("normaal_dal", True, True),
        ("day_ahead_15min", True, False),
    ]


def test_a_manager_switches_a_strategy_off_and_on(user, db):
    off = user.put("/pricing-strategies/day_ahead_15min", json={"enabled": False})

    assert off.status_code == 200
    assert off.json()["enabled"] is False
    assert enabled_of(user) == {"normaal_dal": True, "day_ahead_15min": False}
    db.expire_all()
    assert db.get(PricingStrategy, "day_ahead_15min").enabled is False

    on = user.put("/pricing-strategies/day_ahead_15min", json={"enabled": True})

    assert on.json()["enabled"] is True
    assert enabled_of(user) == {"normaal_dal": True, "day_ahead_15min": True}


def test_the_strategy_in_use_cannot_be_switched_off(user):
    response = user.put("/pricing-strategies/normaal_dal", json={"enabled": False})

    assert response.status_code == 409
    assert "in use" in response.json()["detail"]
    assert enabled_of(user)["normaal_dal"] is True


def test_the_strategy_in_use_follows_the_energy_price(user):
    user.put("/energy-price", json={**SETTINGS, "price_type": "day_ahead_15min"})

    in_use = {s["code"]: s["in_use"] for s in user.get("/pricing-strategies/").json()}
    assert in_use == {"normaal_dal": False, "day_ahead_15min": True}
    assert user.put("/pricing-strategies/day_ahead_15min", json={"enabled": False}).status_code == 409
    assert user.put("/pricing-strategies/normaal_dal", json={"enabled": False}).status_code == 200


def test_a_strategy_that_is_off_cannot_be_chosen_for_the_energy_price(user):
    user.put("/pricing-strategies/day_ahead_15min", json={"enabled": False})

    response = user.put("/energy-price", json={**SETTINGS, "price_type": "day_ahead_15min"})

    assert response.status_code == 409
    assert user.get("/energy-price").json()["price_type"] == "normaal_dal"


def test_the_other_energy_price_settings_can_still_be_saved_while_a_strategy_is_off(user):
    user.put("/pricing-strategies/day_ahead_15min", json={"enabled": False})

    response = user.put("/energy-price", json={**SETTINGS, "markup_eur_kwh": 0.02})

    assert response.status_code == 200
    assert user.get("/energy-price").json()["markup_eur_kwh"] == 0.02


def test_an_unknown_strategy_is_refused(user):
    assert user.put("/pricing-strategies/cheapest", json={"enabled": False}).status_code == 422


def test_only_managers_read_or_change_the_strategies(client, login_as, make_resident):
    assert client.get("/pricing-strategies/").status_code == 401

    anna = login_as(make_resident(email="anna@example.com", roles="resident"))

    assert anna.get("/pricing-strategies/").status_code == 403
    assert anna.put("/pricing-strategies/normaal_dal", json={"enabled": True}).status_code == 403
