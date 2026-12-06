"""The general settings: the petrol price starts at 2 euro per liter, everybody signed in reads it, a manager changes it."""
import pytest

from models import Settings


def test_the_petrol_price_starts_at_two_euro_per_liter(user):
    response = user.get("/settings/")

    assert response.status_code == 200
    assert response.json()["petrol_price_eur_liter"] == 2.0


def test_a_resident_who_is_not_a_manager_reads_the_settings(login_as, make_resident):
    anna = login_as(make_resident(email="anna@example.com", roles="resident"))

    assert anna.get("/settings/").json()["petrol_price_eur_liter"] == 2.0


def test_reading_the_settings_needs_a_login(client):
    assert client.get("/settings/").status_code == 401


def test_a_manager_changes_the_petrol_price(user, db):
    response = user.put("/settings/", json={"petrol_price_eur_liter": 2.15})

    assert response.status_code == 200
    assert response.json()["petrol_price_eur_liter"] == 2.15
    assert user.get("/settings/").json()["petrol_price_eur_liter"] == 2.15
    db.expire_all()
    assert db.get(Settings, 1).petrol_price_eur_liter == 2.15


@pytest.mark.parametrize("price", [0, -1])
def test_the_petrol_price_must_be_positive(user, price):
    assert user.put("/settings/", json={"petrol_price_eur_liter": price}).status_code == 422
    assert user.get("/settings/").json()["petrol_price_eur_liter"] == 2.0


def test_a_resident_who_is_not_a_manager_cannot_change_the_settings(login_as, make_resident):
    anna = login_as(make_resident(email="anna@example.com", roles="resident"))

    assert anna.put("/settings/", json={"petrol_price_eur_liter": 3}).status_code == 403
