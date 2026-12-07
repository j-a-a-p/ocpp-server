"""The general settings: the petrol price starts at 2 euro per liter, everybody signed in reads it, a manager changes it."""
import pytest

from models import Settings, SunshineHour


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


LOCATION = {"latitude": 52.37, "longitude": 4.89}


def test_the_location_starts_empty(user):
    body = user.get("/settings/").json()

    assert (body["latitude"], body["longitude"]) == (None, None)


def test_a_manager_sets_the_location(user, db, sunshine_fetches):
    response = user.put("/settings/", json=LOCATION)

    assert response.status_code == 200
    assert (response.json()["latitude"], response.json()["longitude"]) == (52.37, 4.89)
    db.expire_all()
    assert (db.get(Settings, 1).latitude, db.get(Settings, 1).longitude) == (52.37, 4.89)


def test_setting_the_location_leaves_the_petrol_price_alone(user, sunshine_fetches):
    user.put("/settings/", json={"petrol_price_eur_liter": 2.3})

    user.put("/settings/", json=LOCATION)

    assert user.get("/settings/").json()["petrol_price_eur_liter"] == 2.3


def test_setting_the_petrol_price_leaves_the_location_alone(user, sunshine_fetches):
    user.put("/settings/", json=LOCATION)

    user.put("/settings/", json={"petrol_price_eur_liter": 2.3})

    body = user.get("/settings/").json()
    assert (body["latitude"], body["longitude"]) == (52.37, 4.89)


def test_a_manager_removes_the_location(user, sunshine_fetches):
    user.put("/settings/", json=LOCATION)

    response = user.put("/settings/", json={"latitude": None, "longitude": None})

    assert response.status_code == 200
    assert (response.json()["latitude"], response.json()["longitude"]) == (None, None)


@pytest.mark.parametrize("location", [
    {"latitude": 91, "longitude": 4.89},
    {"latitude": -91, "longitude": 4.89},
    {"latitude": 52.37, "longitude": 181},
    {"latitude": 52.37, "longitude": -181},
    {"latitude": 52.37},
    {"longitude": 4.89},
    {"latitude": None, "longitude": 4.89},
])
def test_the_location_must_be_a_real_place(user, location):
    assert user.put("/settings/", json=location).status_code == 422
    assert user.get("/settings/").json()["latitude"] is None


def test_the_petrol_price_cannot_be_removed(user):
    assert user.put("/settings/", json={"petrol_price_eur_liter": None}).status_code == 422


def test_a_resident_who_is_not_a_manager_cannot_set_the_location(login_as, make_resident):
    anna = login_as(make_resident(email="anna@example.com", roles="resident"))

    assert anna.put("/settings/", json=LOCATION).status_code == 403


def test_a_new_location_fetches_the_sunshine_of_that_place(user, db, sunshine_fetches):
    user.put("/settings/", json=LOCATION)

    assert sunshine_fetches == [(52.37, 4.89)]
    assert db.query(SunshineHour).count() == 2


def test_a_moved_location_replaces_the_sunshine(user, db, sunshine_fetches):
    user.put("/settings/", json=LOCATION)

    user.put("/settings/", json={"latitude": 40.0, "longitude": -3.7})

    assert sunshine_fetches == [(52.37, 4.89), (40.0, -3.7)]
    assert db.query(SunshineHour).count() == 2


def test_the_same_location_is_not_fetched_again(user, sunshine_fetches):
    user.put("/settings/", json=LOCATION)

    user.put("/settings/", json=LOCATION)

    assert len(sunshine_fetches) == 1


def test_removing_the_location_removes_the_sunshine(user, db, sunshine_fetches):
    user.put("/settings/", json=LOCATION)

    user.put("/settings/", json={"latitude": None, "longitude": None})

    assert db.query(SunshineHour).count() == 0
    assert len(sunshine_fetches) == 1


def test_the_petrol_price_does_not_fetch_the_sunshine(user, sunshine_fetches):
    user.put("/settings/", json={"petrol_price_eur_liter": 2.3})

    assert sunshine_fetches == []
