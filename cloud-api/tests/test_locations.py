"""The locations of the management portal: where households live, an address, a description or both."""
from datetime import datetime, timedelta

from models import Location, Resident, ResidentStatus
from tariff import local_today


def fields(**values) -> dict:
    return {"street_name": "Hoofdstraat", "house_number": "12", **values}


class TestAccess:
    def test_all_location_endpoints_need_a_login(self, client):
        assert client.get("/locations/").status_code == 401
        assert client.post("/locations/", json=fields()).status_code == 401
        assert client.put("/locations/1", json=fields()).status_code == 401
        assert client.delete("/locations/1").status_code == 401

    def test_managing_locations_is_for_managers(self, login_as, make_resident):
        only_resident = login_as(make_resident(email="ordinary@example.com", roles="resident"))

        assert only_resident.get("/locations/").status_code == 403
        assert only_resident.post("/locations/", json=fields()).status_code == 403
        assert only_resident.put("/locations/1", json=fields()).status_code == 403
        assert only_resident.delete("/locations/1").status_code == 403


class TestLabel:
    """The label shows what is known, concisely: street and number, or only the description, or both."""

    def label(self, user, **values) -> str:
        response = user.post("/locations/", json=values)
        assert response.status_code == 201, response.text
        return response.json()["label"]

    def test_an_address_is_street_and_number(self, user):
        assert self.label(user, street_name="Hoofdstraat", house_number="12", zip_code="3511 AB", city="Utrecht") == "Hoofdstraat 12"

    def test_the_suffix_follows_the_number(self, user):
        assert self.label(user, street_name="Hoofdstraat", house_number="12", house_number_suffix="A") == "Hoofdstraat 12 A"

    def test_a_street_without_a_number(self, user):
        assert self.label(user, street_name="Industrieweg") == "Industrieweg"

    def test_just_a_description(self, user):
        assert self.label(user, description="Unit A") == "Unit A"

    def test_an_address_with_a_description(self, user):
        assert self.label(user, street_name="Hoofdstraat", house_number="12", description="Unit A") == "Hoofdstraat 12, Unit A"


class TestCreating:
    def test_adds_a_location(self, user, db):
        response = user.post("/locations/", json=fields(house_number_suffix="A", zip_code="3511 AB", city="Utrecht", description="Back house"))

        assert response.status_code == 201
        body = response.json()
        assert body["street_name"] == "Hoofdstraat"
        assert (body["zip_code"], body["city"], body["description"]) == ("3511 AB", "Utrecht", "Back house")
        assert (body["household_count"], body["current_household_id"]) == (0, None)
        assert db.query(Location).count() == 2  # and the location of the logged in manager

    def test_cleans_the_spaces_and_stores_empty_values_as_nothing(self, user):
        response = user.post("/locations/", json={
            "street_name": "  Nieuwe   Dorpsstraat ", "house_number": " 3 ", "house_number_suffix": "  ", "zip_code": "", "city": " ",
            "description": " Unit  A ",
        })

        body = response.json()
        assert body["street_name"] == "Nieuwe Dorpsstraat"
        assert body["house_number"] == "3"
        assert body["house_number_suffix"] is None
        assert body["zip_code"] is None and body["city"] is None
        assert body["description"] == "Unit A"

    def test_needs_an_address_or_a_description(self, user):
        assert user.post("/locations/", json={}).status_code == 422
        assert user.post("/locations/", json={"street_name": "  ", "description": " "}).status_code == 422
        assert user.post("/locations/", json={"zip_code": "3511 AB", "city": "Utrecht"}).status_code == 422

    def test_the_parts_of_an_address_belong_together(self, user):
        assert user.post("/locations/", json={"house_number": "12", "description": "Unit A"}).status_code == 422
        assert user.post("/locations/", json={"street_name": "Hoofdstraat", "house_number_suffix": "A"}).status_code == 422
        assert user.post("/locations/", json={"city": "Utrecht", "description": "Unit A"}).status_code == 422

    def test_the_same_place_cannot_be_added_twice(self, user):
        assert user.post("/locations/", json=fields()).status_code == 201

        assert user.post("/locations/", json=fields(street_name="hoofdstraat ")).status_code == 409
        assert user.post("/locations/", json=fields(description="Unit A")).status_code == 201  # another unit at the address
        assert user.post("/locations/", json={"description": "Unit A"}).status_code == 201  # not the same as the unit at the address
        assert user.post("/locations/", json={"description": "unit a"}).status_code == 409


class TestListing:
    def test_lists_the_locations_by_street_and_number_with_descriptions_last(self, user, make_location):
        make_location("Kerkstraat", "3")
        make_location("Hoofdstraat", "12", "A")
        make_location("Hoofdstraat", "2")
        make_location(description="Unit B")
        make_location(description="Unit A")
        make_location("Hoofdstraat", "12")

        labels = [location["label"] for location in user.get("/locations/").json()]

        # "Unit 1" is the location of the logged in manager.
        assert labels == [
            "Hoofdstraat 2", "Hoofdstraat 12", "Hoofdstraat 12 A", "Kerkstraat 3", "Unit 1", "Unit A", "Unit B",
        ]

    def test_tells_how_many_households_there_were_and_who_lives_there_now(self, user, make_resident, make_location):
        home = make_location("Hoofdstraat", "12")
        today = local_today()
        make_resident(
            email="old@example.com", roles="resident", location=home,
            residency_start_date=today - timedelta(days=100), residency_end_date=today - timedelta(days=10),
        )
        current = make_resident(email="new@example.com", roles="resident", location=home, residency_start_date=today - timedelta(days=9))

        location = next(entry for entry in user.get("/locations/").json() if entry["id"] == home.id)

        assert location["household_count"] == 2
        assert location["current_household_id"] == current.household_id


class TestInvitation:
    """Not whether someone lives there, but where the main member stands: active, invited, expired or not invited."""

    def location_of(self, user, home) -> dict:
        return next(entry for entry in user.get("/locations/").json() if entry["id"] == home.id)

    def test_a_location_without_a_household_is_not_invited(self, user, make_location):
        home = make_location("Hoofdstraat", "12")

        location = self.location_of(user, home)

        assert location["invitation"] == "not_invited"
        assert (location["main_member_id"], location["main_member_name"], location["main_member_email"]) == (None, None, None)

    def test_an_active_main_member(self, user, make_resident, make_location):
        home = make_location("Hoofdstraat", "12")
        anna = make_resident(email="anna@example.com", full_name="Anna", roles="resident", location=home)

        location = self.location_of(user, home)

        assert location["invitation"] == "active"
        assert (location["main_member_id"], location["main_member_name"], location["main_member_email"]) == (
            anna.id, "Anna", "anna@example.com",
        )

    def test_an_invitation_that_can_still_be_used(self, user, make_resident, make_location):
        home = make_location("Hoofdstraat", "12")
        make_resident(
            email="anna@example.com", roles="resident", location=home, status=ResidentStatus.INVITED,
            invite_expires_at=datetime.utcnow() + timedelta(hours=1),
        )

        assert self.location_of(user, home)["invitation"] == "invited"

    def test_an_invitation_that_has_expired(self, user, make_resident, make_location):
        home = make_location("Hoofdstraat", "12")
        anna = make_resident(
            email="anna@example.com", roles="resident", location=home, status=ResidentStatus.INVITED,
            invite_expires_at=datetime.utcnow() - timedelta(minutes=1),
        )

        location = self.location_of(user, home)

        assert location["invitation"] == "expired"
        assert location["main_member_id"] == anna.id  # the one to invite again

    def test_an_invitation_without_an_expiry_cannot_be_used(self, user, make_resident, make_location):
        home = make_location("Hoofdstraat", "12")
        make_resident(email="anna@example.com", roles="resident", location=home, status=ResidentStatus.INVITED)

        assert self.location_of(user, home)["invitation"] == "expired"

    def test_a_household_that_moves_in_later_counts_when_nobody_lives_there(self, user, make_resident, make_location):
        home = make_location("Hoofdstraat", "12")
        make_resident(
            email="anna@example.com", roles="resident", location=home, status=ResidentStatus.INVITED,
            invite_expires_at=datetime.utcnow() + timedelta(days=1), residency_start_date=local_today() + timedelta(days=30),
        )

        location = self.location_of(user, home)

        assert location["invitation"] == "invited"
        assert location["current_household_id"] is None

    def test_the_next_household_is_the_one_that_starts_first(self, user, make_resident, make_location):
        home = make_location("Hoofdstraat", "12")
        today = local_today()
        make_resident(
            email="later@example.com", roles="resident", location=home, status=ResidentStatus.INVITED,
            invite_expires_at=datetime.utcnow() - timedelta(days=1), residency_start_date=today + timedelta(days=60),
        )
        make_resident(
            email="sooner@example.com", roles="resident", location=home, residency_start_date=today + timedelta(days=10),
        )

        assert self.location_of(user, home)["main_member_email"] == "sooner@example.com"
        assert self.location_of(user, home)["invitation"] == "active"

    def test_the_household_that_lives_there_comes_before_one_that_moves_in(self, user, make_resident, make_location):
        home = make_location("Hoofdstraat", "12")
        today = local_today()
        make_resident(
            email="now@example.com", roles="resident", location=home, status=ResidentStatus.INVITED,
            invite_expires_at=datetime.utcnow() + timedelta(days=1), residency_start_date=today - timedelta(days=5),
            residency_end_date=today + timedelta(days=20),
        )
        make_resident(email="next@example.com", roles="resident", location=home, residency_start_date=today + timedelta(days=21))

        location = self.location_of(user, home)

        assert location["main_member_email"] == "now@example.com"
        assert location["invitation"] == "invited"

    def test_a_household_that_has_ended_is_not_invited_again_by_itself(self, user, make_resident, make_location):
        home = make_location("Hoofdstraat", "12")
        today = local_today()
        make_resident(
            email="old@example.com", roles="resident", location=home,
            residency_start_date=today - timedelta(days=100), residency_end_date=today - timedelta(days=10),
        )

        location = self.location_of(user, home)

        assert location["invitation"] == "not_invited"
        assert location["main_member_id"] is None
        assert location["household_count"] == 1

    def test_the_main_member_decides_not_the_other_members(self, user, make_resident, make_location):
        home = make_location("Hoofdstraat", "12")
        anna = make_resident(email="anna@example.com", roles="resident", location=home)
        make_resident(
            email="bob@example.com", roles="resident", household_id=anna.household_id, is_main_member=False,
            status=ResidentStatus.INVITED, invite_expires_at=datetime.utcnow() - timedelta(days=1),
        )

        assert self.location_of(user, home)["invitation"] == "active"

    def test_every_response_of_the_locations_has_an_invitation(self, user):
        response = user.post("/locations/", json=fields(house_number="99"))

        assert response.status_code == 201
        assert response.json()["invitation"] == "not_invited"
        assert user.put(f"/locations/{response.json()['id']}", json=fields(house_number="98")).json()["invitation"] == "not_invited"


class TestEditing:
    def test_changes_a_location_and_its_households_follow(self, user, make_resident, make_location, db):
        home = make_location("Hoofdstraat", "12")
        anna = make_resident(email="anna@example.com", roles="resident", location=home)

        response = user.put(f"/locations/{home.id}", json=fields(house_number="14", description="Front"))

        assert response.status_code == 200
        assert response.json()["label"] == "Hoofdstraat 14, Front"
        db.expire_all()
        assert db.get(Resident, anna.id).location.label == "Hoofdstraat 14, Front"

    def test_a_location_can_keep_its_own_values(self, user, make_location):
        home = make_location("Hoofdstraat", "12")

        assert user.put(f"/locations/{home.id}", json=fields(city="Utrecht", zip_code="3511 AB")).status_code == 200

    def test_cannot_become_another_location(self, user, make_location):
        make_location("Hoofdstraat", "12")
        other = make_location("Kerkstraat", "3")

        assert user.put(f"/locations/{other.id}", json=fields()).status_code == 409

    def test_needs_an_address_or_a_description(self, user, make_location):
        home = make_location("Hoofdstraat", "12")

        assert user.put(f"/locations/{home.id}", json={}).status_code == 422

    def test_unknown_location(self, user):
        assert user.put("/locations/9999", json=fields()).status_code == 404


class TestRemoving:
    def test_removes_a_location_without_households(self, user, make_location, db):
        spare_id = make_location("Hoofdstraat", "12").id

        assert user.delete(f"/locations/{spare_id}").status_code == 204

        db.expire_all()
        assert db.get(Location, spare_id) is None

    def test_a_location_with_households_stays(self, user, make_resident, make_location, db):
        home_id = make_location("Hoofdstraat", "12").id
        make_resident(email="anna@example.com", roles="resident", location_id=home_id)

        response = user.delete(f"/locations/{home_id}")

        assert response.status_code == 409
        db.expire_all()
        assert db.get(Location, home_id) is not None

    def test_unknown_location(self, user):
        assert user.delete("/locations/9999").status_code == 404
