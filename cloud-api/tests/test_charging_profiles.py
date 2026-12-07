"""The charging profiles are provided with the system. Management reads them, a resident chooses one."""
from models import ChargingProfile, ProfileStatus, ProfileType

LOCATION = {"latitude": 52.37, "longitude": 4.89}


def by_name(user):
    return {profile["name"]: profile for profile in user.get("/charging-profiles/").json()}


def choices(user):
    return {profile["name"]: profile for profile in user.get("/charging-profiles/mine").json()["profiles"]}


class TestAccess:
    def test_need_a_login(self, client):
        assert client.get("/charging-profiles/").status_code == 401
        assert client.get("/charging-profiles/1").status_code == 401

    def test_a_resident_who_is_not_a_manager_cannot_read_the_overview(self, login_as, make_resident):
        anna = login_as(make_resident(email="anna@example.com", roles="resident"))

        assert anna.get("/charging-profiles/").status_code == 403


class TestTheyCannotBeChanged:
    def test_there_is_no_way_to_create_one(self, user):
        response = user.post("/charging-profiles/", json={"name": "x", "profile_type": "power_schedule"})

        assert response.status_code == 405

    def test_there_is_no_way_to_change_one(self, user):
        standard = by_name(user)["standard"]

        assert user.put(f"/charging-profiles/{standard['id']}", json={"name": "x"}).status_code == 405
        assert user.put(f"/charging-profiles/{standard['id']}/inactivate").status_code in (404, 405)
        assert user.put(f"/charging-profiles/{standard['id']}/reactivate").status_code in (404, 405)
        assert user.delete(f"/charging-profiles/{standard['id']}").status_code == 405

    def test_the_old_type_overview_is_gone(self, user):
        assert user.get("/charging-profiles/types/available").status_code == 404


class TestReading:
    def test_the_profiles_are_standard_boost_and_sunshine(self, user):
        profiles = user.get("/charging-profiles/").json()

        assert [profile["name"] for profile in profiles] == ["standard", "boost", "sunshine"]
        assert [profile["profile_type"] for profile in profiles] == ["power_schedule", "power_schedule", "sunshine"]
        assert [profile["is_default"] for profile in profiles] == [True, False, False]
        assert all(profile["status"] == "Active" for profile in profiles)

    def test_what_each_profile_does(self, user):
        profiles = by_name(user)

        assert profiles["standard"]["summary"] == "11 kW, no charging between 16:00 and 22:00"
        assert profiles["standard"]["periods"] == [
            {"start_minute": 0, "limit_kw": 11}, {"start_minute": 960, "limit_kw": 0}, {"start_minute": 1320, "limit_kw": 11},
        ]
        assert profiles["boost"]["summary"] == "22 kW"
        assert profiles["sunshine"]["summary"] == "up to 22 kW, following the strength of the sun"

    def test_get_one(self, user):
        sunshine = by_name(user)["sunshine"]

        assert user.get(f"/charging-profiles/{sunshine['id']}").json()["name"] == "sunshine"

    def test_unknown_profile(self, user):
        assert user.get("/charging-profiles/9999").status_code == 404

    def test_old_max_current_profiles_are_not_shown(self, user, db):
        legacy = ChargingProfile(
            name="Night limit", profile_type=ProfileType.MAX_CURRENT, status=ProfileStatus.ACTIVE, max_current=16.0,
        )
        db.add(legacy)
        db.commit()

        assert "Night limit" not in by_name(user)
        assert user.get(f"/charging-profiles/{legacy.id}").status_code == 404

    def test_sunshine_waits_for_the_location(self, user):
        profiles = by_name(user)

        assert profiles["standard"]["unavailable_reason"] is None
        assert profiles["boost"]["unavailable_reason"] is None
        assert profiles["sunshine"]["unavailable_reason"] == "Set the location in Settings first"

    def test_sunshine_is_available_once_the_location_is_set(self, user, sunshine_fetches):
        user.put("/settings/", json=LOCATION)

        assert by_name(user)["sunshine"]["unavailable_reason"] is None


class TestTheProfilesAResidentCanChoose:
    def test_need_a_login(self, client):
        assert client.get("/charging-profiles/mine").status_code == 401
        assert client.put("/charging-profiles/mine", json={"profile_id": 1}).status_code == 401

    def test_a_manager_who_is_not_a_resident_cannot_choose(self, make_resident, login_as):
        manager = make_resident(email="boss@example.com", roles="manager")

        assert login_as(manager).get("/charging-profiles/mine").status_code == 403

    def test_standard_is_the_default_and_boost_is_full_power(self, user):
        body = user.get("/charging-profiles/mine").json()
        profiles = {profile["name"]: profile for profile in body["profiles"]}

        assert list(profiles) == ["standard", "boost"]
        assert profiles["standard"]["summary"] == "11 kW, no charging between 16:00 and 22:00"
        assert profiles["boost"]["summary"] == "22 kW"
        assert body["selected_id"] == profiles["standard"]["id"]

    def test_sunshine_is_offered_once_the_location_is_set(self, user, sunshine_fetches):
        user.put("/settings/", json=LOCATION)

        assert list(choices(user)) == ["standard", "boost", "sunshine"]

    def test_the_resident_can_switch_to_boost(self, user, me, db):
        boost = choices(user)["boost"]

        response = user.put("/charging-profiles/mine", json={"profile_id": boost["id"]})

        assert response.status_code == 200
        assert response.json()["selected_id"] == boost["id"]
        db.expire_all()
        assert db.get(type(me), me.id).charging_profile_id == boost["id"]

    def test_the_resident_can_switch_to_sunshine(self, user, sunshine_fetches):
        user.put("/settings/", json=LOCATION)
        sunshine = choices(user)["sunshine"]

        response = user.put("/charging-profiles/mine", json={"profile_id": sunshine["id"]})

        assert response.status_code == 200
        assert response.json()["selected_id"] == sunshine["id"]

    def test_sunshine_cannot_be_chosen_without_a_location(self, user, db):
        sunshine = by_name(user)["sunshine"]

        assert user.put("/charging-profiles/mine", json={"profile_id": sunshine["id"]}).status_code == 404

    def test_a_resident_on_sunshine_is_back_on_standard_when_the_location_is_removed(self, user, sunshine_fetches):
        user.put("/settings/", json=LOCATION)
        sunshine = choices(user)["sunshine"]
        user.put("/charging-profiles/mine", json={"profile_id": sunshine["id"]})

        user.put("/settings/", json={"latitude": None, "longitude": None})

        body = user.get("/charging-profiles/mine").json()
        assert [profile["name"] for profile in body["profiles"]] == ["standard", "boost"]
        assert body["selected_id"] == choices(user)["standard"]["id"]

    def test_a_profile_that_is_not_a_choice_is_refused(self, user):
        assert user.put("/charging-profiles/mine", json={"profile_id": 9999}).status_code == 404
