"""Managing residents: inviting, activating, roles, locations, households and residency lifecycle."""
from datetime import date, datetime, timedelta

import pytest

import invite
from conftest import INVITE_URL
from models import Household, Resident, ResidentStatus
from tariff import local_today


def reload(db, resident_id) -> Resident:
    db.expire_all()
    return db.get(Resident, resident_id)


# The location Hoofdstraat 12. Its id is known once the test has started, see the fixture below.
HOME = {"location_id": None}


@pytest.fixture(autouse=True)
def home(make_location):
    location = make_location("Hoofdstraat", "12", zip_code="1234 AB", city="Utrecht")
    HOME["location_id"] = location.id
    return location


def new_resident(
    email="dave@example.com",
    full_name="Dave Dee",
    roles=("resident",),
    residency_start_date="2026-01-01",
    **fields,
) -> dict:
    """The body of an invitation. A resident gets the location HOME and a start date unless overridden."""
    body = {"full_name": full_name, "email": email, "roles": list(roles)}
    if "resident" in roles:
        body.update({**HOME, "residency_start_date": residency_start_date, **fields})
    return body


class TestAccess:
    def test_all_resident_endpoints_need_a_login(self, client):
        assert client.get("/residents/").status_code == 401
        assert client.get("/residents/1").status_code == 401
        assert client.post("/residents/", json=new_resident()).status_code == 401
        assert client.put("/residents/1", json={"full_name": "A", "roles": ["manager"]}).status_code == 401
        assert client.post("/residents/1/send-invitation").status_code == 401
        assert client.get("/residents/household-members").status_code == 401
        assert client.post("/residents/household-members", json={"full_name": "A", "email": "a@example.com"}).status_code == 401

    def test_managing_residents_is_for_managers(self, login_as, make_resident):
        only_resident = login_as(make_resident(email="ordinary@example.com", roles="resident"))

        assert only_resident.get("/residents/").status_code == 403
        assert only_resident.get("/residents/1").status_code == 403
        assert only_resident.post("/residents/", json=new_resident()).status_code == 403
        assert only_resident.put("/residents/1", json={"full_name": "A", "roles": ["manager"]}).status_code == 403
        assert only_resident.post("/residents/1/send-invitation").status_code == 403

    def test_a_manager_who_is_not_a_resident_can_manage_residents(self, login_as, make_resident):
        manager = login_as(make_resident(email="boss@example.com", roles="manager"))

        assert manager.get("/residents/").status_code == 200

    def test_an_account_without_roles_can_do_nothing(self, login_as, make_resident):
        nobody = login_as(make_resident(email="nobody@example.com", roles=""))

        assert nobody.get("/residents/").status_code == 403
        assert nobody.get("/residents/household-members").status_code == 403


class TestListing:
    def test_lists_residents_with_their_status_roles_and_location(self, user, me, make_resident):
        make_resident(
            email="new@example.com", full_name="New One", status=ResidentStatus.INVITED, roles="resident",
            street_name="Kerkstraat", house_number="3", house_number_suffix="A",
        )

        residents = user.get("/residents/").json()

        by_email = {resident["email"]: resident for resident in residents}
        assert set(by_email) == {"me@example.com", "new@example.com"}
        assert by_email["new@example.com"]["status"] == "invited"
        assert by_email["me@example.com"]["status"] == "active"
        assert by_email["me@example.com"]["roles"] == ["manager", "resident"]
        assert by_email["new@example.com"]["roles"] == ["resident"]
        location = by_email["new@example.com"]["location"]
        assert by_email["new@example.com"]["location_id"] == location["id"]
        assert (location["street_name"], location["house_number"], location["house_number_suffix"]) == ("Kerkstraat", "3", "A")
        assert location["label"] == "Kerkstraat 3 A"
        assert by_email["me@example.com"]["household_head_id"] is None

    def test_pagination(self, user, make_resident):
        for number in range(5):
            make_resident(email=f"r{number}@example.com")

        assert len(user.get("/residents/", params={"limit": 2}).json()) == 2
        assert len(user.get("/residents/", params={"skip": 4, "limit": 10}).json()) == 2

    def test_one_resident(self, user, me):
        assert user.get(f"/residents/{me.id}").json()["email"] == "me@example.com"

    def test_unknown_resident(self, user):
        assert user.get("/residents/9999").status_code == 404


class TestInviting:
    def test_new_resident_is_invited_and_gets_a_mail(self, user, db, outbox):
        response = user.post("/residents/", json=new_resident())

        assert response.status_code == 200
        assert response.json()["status"] == "invited"
        resident = db.query(Resident).filter_by(email="dave@example.com").one()
        assert resident.status == ResidentStatus.INVITED
        assert resident.invite_token
        assert len(outbox) == 1
        assert outbox[0]["recipient"] == "dave@example.com"
        assert f"{INVITE_URL}/activate?token={resident.invite_token}" in outbox[0]["body"]

    def test_the_invitation_has_a_styled_html_version_next_to_the_text(self, user, db, outbox):
        user.post("/residents/", json=new_resident())

        resident = db.query(Resident).filter_by(email="dave@example.com").one()
        html = outbox[0]["html"]
        assert f'href="{INVITE_URL}/activate?token={resident.invite_token}"' in html
        assert "Activate my account" in html and "#0d9488" in html

    def test_invitation_is_valid_for_30_days(self, user, db, outbox):
        user.post("/residents/", json=new_resident())

        expires = db.query(Resident).filter_by(email="dave@example.com").one().invite_expires_at
        assert timedelta(days=29) < expires - datetime.utcnow() <= timedelta(days=30)
        assert "This invitation expires in 30 days." in outbox[0]["body"]
        assert "This invitation expires in 30 days." in outbox[0]["html"]

    def test_email_must_be_unique(self, user, outbox):
        first = user.post("/residents/", json=new_resident(full_name="Dave"))
        second = user.post("/residents/", json=new_resident(full_name="Dave Again"))

        assert first.status_code == 200
        assert second.status_code == 400
        assert len(outbox) == 1

    def test_resident_is_created_even_when_the_mail_fails(self, user, db, monkeypatch):
        class BrokenSender:
            def send_email(self, **_):
                raise RuntimeError("SES is down")

        monkeypatch.setattr(invite, "SESEmailSender", BrokenSender)

        response = user.post("/residents/", json=new_resident())

        assert response.status_code == 200
        assert db.query(Resident).filter_by(email="dave@example.com").count() == 1

    def test_resend_with_an_expired_invitation_makes_a_new_token(self, user, db, make_resident, outbox):
        resident = make_resident(
            email="dave@example.com", status=ResidentStatus.INVITED,
            invite_token="old", invite_expires_at=datetime.utcnow() - timedelta(days=1),
        )

        response = user.post(f"/residents/{resident.id}/send-invitation")

        assert response.status_code == 200
        assert reload(db, resident.id).invite_token != "old"
        assert len(outbox) == 1

    def test_an_invitation_can_be_sent_again_while_the_first_is_still_valid(self, user, db, make_resident, outbox):
        resident = make_resident(
            email="dave@example.com", status=ResidentStatus.INVITED, roles="resident",
            invite_token="current", invite_expires_at=datetime.utcnow() + timedelta(days=1),
        )

        response = user.post(f"/residents/{resident.id}/send-invitation")

        assert response.status_code == 200
        stored = reload(db, resident.id)
        # The link of the first mail no longer works, the new one lasts the full 30 days.
        assert stored.invite_token not in (None, "current")
        assert timedelta(days=29) < stored.invite_expires_at - datetime.utcnow() <= timedelta(days=30)
        assert [mail["recipient"] for mail in outbox] == ["dave@example.com"]
        assert f"{INVITE_URL}/activate?token={stored.invite_token}" in outbox[0]["body"]

    def test_the_second_invitation_follows_the_roles_too(self, user, make_resident, outbox):
        resident = make_resident(email="eve@example.com", status=ResidentStatus.INVITED, roles="manager")

        user.post(f"/residents/{resident.id}/send-invitation")

        assert "management portal" in outbox[0]["subject"]
        assert "Resident portal" not in outbox[0]["body"]

    def test_an_account_that_is_active_is_not_invited_again(self, user, make_resident, outbox):
        resident = make_resident(email="dave@example.com", status=ResidentStatus.ACTIVE)

        response = user.post(f"/residents/{resident.id}/send-invitation")

        assert response.status_code == 400
        assert outbox == []

    def test_when_the_mail_fails_the_second_invitation_reports_it(self, user, make_resident, monkeypatch):
        class BrokenSender:
            def send_email(self, **_):
                raise RuntimeError("SES is down")

        monkeypatch.setattr(invite, "SESEmailSender", BrokenSender)
        resident = make_resident(email="dave@example.com", status=ResidentStatus.INVITED)

        assert user.post(f"/residents/{resident.id}/send-invitation").status_code == 500


class TestInvitationMailFollowsTheRoles:
    """The mail tells the invitee about the portals of their own roles, and links to those only."""

    def invited_mail(self, user, outbox, roles):
        assert user.post("/residents/", json=new_resident(roles=roles)).status_code == 200
        return outbox[0]

    def test_a_manager_is_invited_to_the_management_portal_not_as_a_resident(self, user, outbox):
        mail = self.invited_mail(user, outbox, ["manager"])

        assert mail["subject"] == "You are invited to the Charger management portal"
        for text in (mail["body"], mail["html"]):
            assert "https://charge.example.test/management-ui/" in text
            assert "Resident portal" not in text
            assert "charging cards" not in text
        assert "manage residents" in mail["body"]
        assert "Management portal" in mail["html"]

    def test_a_resident_is_invited_to_the_resident_portal_not_to_management(self, user, outbox):
        mail = self.invited_mail(user, outbox, ["resident"])

        assert mail["subject"] == "You are invited to the Charger resident portal"
        for text in (mail["body"], mail["html"]):
            assert "Resident portal" in text
            assert "management-ui" not in text
        assert "charging cards" in mail["body"]

    def test_someone_who_is_both_gets_both_portals(self, user, outbox):
        mail = self.invited_mail(user, outbox, ["manager", "resident"])

        assert mail["subject"] == "You are invited to Charger"
        for text in (mail["body"], mail["html"]):
            assert "https://charge.example.test/resident-ui/" in text and "Resident portal" in text
            assert "https://charge.example.test/management-ui/" in text and "Management portal" in text
        assert "charging cards" in mail["body"] and "manage residents" in mail["body"]

    def test_everybody_activates_through_the_same_link(self, user, db, outbox):
        mail = self.invited_mail(user, outbox, ["manager"])

        token = db.query(Resident).filter_by(email="dave@example.com").one().invite_token
        assert f"{INVITE_URL}/activate?token={token}" in mail["body"]
        assert f'href="{INVITE_URL}/activate?token={token}"' in mail["html"]

    def test_a_household_member_is_invited_to_the_resident_portal(self, login_as, make_resident, outbox):
        head = make_resident(email="head@example.com", roles="resident", **HOME)
        client = login_as(head)

        client.post("/residents/household-members", json={"full_name": "Kid", "email": "kid@example.com"})

        assert outbox[0]["subject"] == "You are invited to the Charger resident portal"

    def test_invitation_for_an_unknown_resident(self, user):
        assert user.post("/residents/9999/send-invitation").status_code == 404


class TestRolesAndLocationOfAnInvitation:
    def test_a_resident_is_invited_at_a_location(self, user, db, make_location):
        unit = make_location("Hoofdstraat", "12", "A", description="Unit B")

        response = user.post("/residents/", json=new_resident(location_id=unit.id))

        body = response.json()
        assert body["roles"] == ["resident"]
        assert body["location_id"] == unit.id
        assert body["location"]["label"] == "Hoofdstraat 12 A, Unit B"
        stored = db.query(Resident).filter_by(email="dave@example.com").one()
        assert stored.roles == "resident"
        assert stored.household_head_id is None
        assert stored.household.location_id == unit.id

    def test_a_location_can_be_just_a_description(self, user, make_location):
        unit = make_location(description="Unit A")

        response = user.post("/residents/", json=new_resident(location_id=unit.id))

        assert response.status_code == 200
        assert response.json()["location"]["label"] == "Unit A"

    def test_a_resident_needs_a_location_that_exists(self, user, outbox):
        no_location = user.post("/residents/", json={"full_name": "A", "email": "a@example.com", "roles": ["resident"], "residency_start_date": "2026-01-01"})
        unknown = user.post("/residents/", json=new_resident(location_id=9999))

        assert no_location.status_code == 422
        assert unknown.status_code == 404
        assert outbox == []

    def test_a_manager_who_is_not_a_resident_needs_no_location(self, user, db):
        response = user.post("/residents/", json=new_resident(email="boss@example.com", roles=("manager",)))

        assert response.status_code == 200
        assert response.json()["roles"] == ["manager"]
        assert response.json()["location"] is None
        assert response.json()["location_id"] is None

    def test_a_location_is_not_used_for_an_account_that_is_not_a_resident(self, user, db):
        response = user.post("/residents/", json={**new_resident(email="boss@example.com", roles=("manager",)), **HOME})

        assert response.json()["location_id"] is None
        assert db.query(Household).filter_by(location_id=HOME["location_id"]).count() == 0

    def test_someone_can_be_manager_and_resident(self, user):
        response = user.post("/residents/", json=new_resident(roles=("resident", "manager")))

        assert response.json()["roles"] == ["manager", "resident"]

    def test_at_least_one_role_is_needed(self, user):
        assert user.post("/residents/", json={"full_name": "A", "email": "a@example.com", "roles": []}).status_code == 422
        assert user.post("/residents/", json={"full_name": "A", "email": "a@example.com"}).status_code == 422

    def test_an_unknown_role_is_refused(self, user):
        response = user.post("/residents/", json={**new_resident(), "roles": ["resident", "admin"]})

        assert response.status_code == 422

    def test_a_role_given_twice_is_stored_once(self, user, db):
        user.post("/residents/", json=new_resident(roles=("resident", "resident", "manager")))

        assert db.query(Resident).filter_by(email="dave@example.com").one().roles == "manager,resident"

    def test_a_resident_needs_a_residency_start_date(self, user, outbox):
        body = {"full_name": "A", "email": "a@example.com", "roles": ["resident"], **HOME}
        assert user.post("/residents/", json=body).status_code == 422
        assert outbox == []


class TestEditing:
    def edit(self, client, resident, **changes):
        body = {
            "full_name": resident.full_name,
            "roles": resident.roles.split(","),
            "location_id": resident.location_id,
            **changes,
        }
        return client.put(f"/residents/{resident.id}", json=body)

    def test_changes_the_name_and_the_location(self, user, make_resident, make_location, db):
        anna = make_resident(email="anna@example.com", roles="resident", **HOME)
        kerkstraat = make_location("Kerkstraat", "3", "B")

        response = self.edit(user, anna, full_name="Anna Anderson", location_id=kerkstraat.id)

        assert response.status_code == 200
        stored = reload(db, anna.id)
        assert stored.full_name == "Anna Anderson"
        assert stored.location_id == kerkstraat.id
        assert response.json()["location"]["label"] == "Kerkstraat 3 B"

    def test_an_existing_resident_can_move_to_another_location(self, user, me, db):
        response = self.edit(user, me, **HOME)

        assert response.status_code == 200
        assert reload(db, me.id).location_id == HOME["location_id"]

    def test_the_location_must_exist(self, user, me):
        assert self.edit(user, me, location_id=9999).status_code == 404

    def test_the_email_cannot_be_changed(self, user, make_resident, db):
        anna = make_resident(email="anna@example.com", roles="resident", street_name="Hoofdstraat", house_number="12")

        self.edit(user, anna, email="other@example.com")

        assert reload(db, anna.id).email == "anna@example.com"

    def test_an_unknown_resident(self, user):
        assert user.put("/residents/9999", json={"full_name": "A", "roles": ["manager"]}).status_code == 404

    def test_becoming_a_resident_needs_a_location(self, user, make_resident):
        boss = make_resident(email="boss@example.com", roles="manager")

        response = user.put(f"/residents/{boss.id}", json={"full_name": "Boss", "roles": ["manager", "resident"]})

        assert response.status_code == 422

    def test_a_manager_can_become_a_resident(self, user, make_resident, db):
        boss = make_resident(email="boss@example.com", roles="manager")

        response = user.put(f"/residents/{boss.id}", json={"full_name": "Boss", "roles": ["manager", "resident"], **HOME})

        assert response.status_code == 200
        stored = reload(db, boss.id)
        assert stored.roles == "manager,resident"
        assert stored.location_id == HOME["location_id"]

    def test_no_longer_a_resident_has_no_location(self, user, make_resident, db):
        both = make_resident(email="both@example.com", roles="manager,resident", street_name="Hoofdstraat", house_number="12")

        response = user.put(f"/residents/{both.id}", json={"full_name": "Both", "roles": ["manager"]})

        assert response.status_code == 200
        stored = reload(db, both.id)
        assert stored.roles == "manager"
        assert stored.location is None

    def test_a_new_location_moves_the_household_along(self, user, make_resident, make_location, db):
        head = make_resident(email="head@example.com", roles="resident", **HOME)
        member = make_resident(email="member@example.com", roles="resident", household_head_id=head.id, **HOME)
        kerkstraat = make_location("Kerkstraat", "3", "A", "5678 CD", "Amersfoort")

        self.edit(user, head, location_id=kerkstraat.id)

        assert reload(db, member.id).location_id == kerkstraat.id

    def test_a_resident_with_household_members_stays_a_resident(self, user, make_resident, db):
        head = make_resident(email="head@example.com", roles="manager,resident", street_name="Hoofdstraat", house_number="12")
        make_resident(email="member@example.com", roles="resident", household_head_id=head.id, street_name="Hoofdstraat", house_number="12")

        response = self.edit(user, head, roles=["manager"])

        assert response.status_code == 409
        assert reload(db, head.id).roles == "manager,resident"

    def test_a_household_member_can_only_be_renamed(self, user, make_resident, make_location, db):
        head = make_resident(email="head@example.com", roles="resident", **HOME)
        member = make_resident(
            email="member@example.com", full_name="Old Name", roles="resident", household_head_id=head.id, **HOME,
        )
        elsewhere = make_location("Elsewhere", "99")

        renamed = self.edit(user, member, full_name="New Name", location_id=elsewhere.id)
        promoted = self.edit(user, member, roles=["manager", "resident"])

        assert renamed.status_code == 200
        assert promoted.status_code == 400
        stored = reload(db, member.id)
        assert stored.full_name == "New Name"
        assert stored.location_id == HOME["location_id"]
        assert stored.roles == "resident"


class TestTheLastManager:
    """There must always be somebody who can manage."""

    def test_the_only_manager_cannot_remove_the_manager_role_from_themselves(self, user, me, db):
        response = user.put(f"/residents/{me.id}", json={"full_name": "Me", "roles": ["resident"], **HOME})

        assert response.status_code == 409
        assert "at least one manager" in response.json()["detail"]
        assert reload(db, me.id).roles == "manager,resident"

    def test_a_manager_can_step_down_when_another_active_manager_remains(self, user, me, make_resident, db):
        make_resident(email="other@example.com", roles="manager")

        response = user.put(f"/residents/{me.id}", json={"full_name": "Me", "roles": ["resident"], **HOME})

        assert response.status_code == 200
        assert reload(db, me.id).roles == "resident"

    def test_a_manager_who_has_not_activated_yet_does_not_count(self, user, me, make_resident, db):
        make_resident(email="invited@example.com", roles="manager", status=ResidentStatus.INVITED)

        response = user.put(f"/residents/{me.id}", json={"full_name": "Me", "roles": ["resident"], **HOME})

        assert response.status_code == 409
        assert reload(db, me.id).roles == "manager,resident"

    def test_the_last_manager_can_still_change_other_things(self, user, me, db):
        response = user.put(f"/residents/{me.id}", json={"full_name": "New Name", "roles": ["manager", "resident"], **HOME})

        assert response.status_code == 200
        assert reload(db, me.id).full_name == "New Name"

    def test_the_last_manager_who_is_not_a_resident_stays_a_manager(self, login_as, make_resident):
        boss = make_resident(email="boss@example.com", roles="manager")

        response = login_as(boss).put(f"/residents/{boss.id}", json={"full_name": "Boss", "roles": ["resident"], **HOME})

        assert response.status_code == 409

    def test_a_manager_can_take_the_role_from_another_manager_while_one_remains(self, user, me, make_resident, db):
        other = make_resident(email="other@example.com", roles="manager,resident", street_name="Hoofdstraat", house_number="12")

        response = user.put(f"/residents/{other.id}", json={"full_name": "Other", "roles": ["resident"], **HOME})

        assert response.status_code == 200
        assert reload(db, other.id).roles == "resident"


class TestHouseholdMembers:
    def head(self, make_resident, **extra):
        return make_resident(
            email="head@example.com", full_name="Head", roles="resident",
            street_name="Hoofdstraat", house_number="12", house_number_suffix="A", **extra,
        )

    def test_a_resident_invites_a_household_member_at_their_own_location(self, login_as, make_resident, db, outbox):
        head = self.head(make_resident)

        response = login_as(head).post("/residents/household-members", json={"full_name": "Bob", "email": "bob@example.com"})

        assert response.status_code == 200
        body = response.json()
        assert body["roles"] == ["resident"]
        assert body["household_head_id"] == head.id
        assert body["location_id"] == head.location_id
        assert body["location"]["label"] == "Hoofdstraat 12 A"
        assert body["status"] == "invited"
        stored = db.query(Resident).filter_by(email="bob@example.com").one()
        assert stored.invite_token
        assert [mail["recipient"] for mail in outbox] == ["bob@example.com"]
        assert f"{INVITE_URL}/activate?token={stored.invite_token}" in outbox[0]["body"]

    def test_the_location_cannot_be_chosen_by_the_resident(self, login_as, make_resident, make_location):
        head = self.head(make_resident)
        elsewhere = make_location("Elsewhere", "99")

        response = login_as(head).post("/residents/household-members", json={
            "full_name": "Bob", "email": "bob@example.com", "location_id": elsewhere.id, "roles": ["manager"],
        })

        assert response.status_code == 200
        assert response.json()["location_id"] == head.location_id
        assert response.json()["roles"] == ["resident"]

    def test_a_manager_who_is_also_a_resident_can_invite_their_household(self, user, me, db):
        response = user.post("/residents/household-members", json={"full_name": "Bob", "email": "bob@example.com"})

        assert response.status_code == 200
        assert response.json()["household_head_id"] == me.id
        assert response.json()["household_id"] == me.household_id
        assert response.json()["is_main_member"] is False

    def test_a_manager_who_is_not_a_resident_has_no_household(self, login_as, make_resident):
        boss = login_as(make_resident(email="boss@example.com", roles="manager"))

        assert boss.post("/residents/household-members", json={"full_name": "Bob", "email": "bob@example.com"}).status_code == 403
        assert boss.get("/residents/household-members").status_code == 403

    def test_a_household_member_cannot_invite_others(self, login_as, make_resident, outbox):
        head = self.head(make_resident)
        member = make_resident(
            email="member@example.com", roles="resident", household_head_id=head.id,
            street_name="Hoofdstraat", house_number="12", house_number_suffix="A",
        )

        response = login_as(member).post("/residents/household-members", json={"full_name": "Eve", "email": "eve@example.com"})

        assert response.status_code == 403
        assert outbox == []

    def test_a_resident_without_a_household_cannot_invite_yet(self, login_as, make_resident, db, outbox):
        head = make_resident(email="head@example.com", roles="resident")
        head.household_id = None
        db.commit()
        resident = login_as(head)

        response = resident.post("/residents/household-members", json={"full_name": "Bob", "email": "bob@example.com"})

        assert response.status_code == 400
        assert outbox == []

    def test_the_email_must_be_unique(self, login_as, make_resident, outbox):
        head = self.head(make_resident)
        make_resident(email="bob@example.com")

        response = login_as(head).post("/residents/household-members", json={"full_name": "Bob", "email": "bob@example.com"})

        assert response.status_code == 400
        assert outbox == []

    def test_the_member_is_created_even_when_the_mail_fails(self, login_as, make_resident, db, monkeypatch):
        head = self.head(make_resident)

        class BrokenSender:
            def send_email(self, **_):
                raise RuntimeError("SES is down")

        monkeypatch.setattr(invite, "SESEmailSender", BrokenSender)

        response = login_as(head).post("/residents/household-members", json={"full_name": "Bob", "email": "bob@example.com"})

        assert response.status_code == 200
        assert db.query(Resident).filter_by(email="bob@example.com").count() == 1

    def test_a_name_and_an_email_are_needed(self, login_as, make_resident):
        head = login_as(self.head(make_resident))

        assert head.post("/residents/household-members", json={"email": "bob@example.com"}).status_code == 422
        assert head.post("/residents/household-members", json={"full_name": "Bob"}).status_code == 422

    def test_a_resident_sees_only_their_own_household(self, login_as, make_resident):
        head = self.head(make_resident)
        other = make_resident(email="other@example.com", roles="resident", street_name="Kerkstraat", house_number="3")
        make_resident(email="bob@example.com", full_name="Bob", roles="resident", household_head_id=head.id, street_name="Hoofdstraat", house_number="12")
        make_resident(email="eve@example.com", full_name="Eve", roles="resident", household_head_id=other.id, street_name="Kerkstraat", house_number="3")

        members = login_as(head).get("/residents/household-members").json()

        assert [member["email"] for member in members] == ["bob@example.com"]

    def test_a_household_member_activates_like_anybody_and_can_then_charge(self, login_as, client, make_resident, db):
        head = self.head(make_resident)
        login_as(head).post("/residents/household-members", json={"full_name": "Bob", "email": "bob@example.com"})
        token = db.query(Resident).filter_by(email="bob@example.com").one().invite_token

        activated = client.post(f"/residents/activate/{token}")

        assert activated.status_code == 200
        assert reload(db, db.query(Resident).filter_by(email="bob@example.com").one().id).status == ResidentStatus.ACTIVE


class TestActivation:
    def invited(self, make_resident, token="invite-token", expires=None):
        return make_resident(
            email="dave@example.com", status=ResidentStatus.INVITED,
            invite_token=token, invite_expires_at=expires or datetime.utcnow() + timedelta(days=1),
        )

    def test_activating_logs_the_resident_in(self, client, db, make_resident):
        resident = self.invited(make_resident)

        response = client.post("/residents/activate/invite-token")

        assert response.status_code == 200
        activated = reload(db, resident.id)
        assert activated.status == ResidentStatus.ACTIVE
        assert activated.invite_token is None
        cookie = response.headers["set-cookie"]
        assert "auth_token=" in cookie and "HttpOnly" in cookie and "Secure" in cookie

    def test_the_answer_tells_the_roles_so_the_portal_can_choose_where_to_go(self, client, make_resident):
        make_resident(
            email="eve@example.com", status=ResidentStatus.INVITED, roles="manager",
            invite_token="manager-token", invite_expires_at=datetime.utcnow() + timedelta(days=1),
        )

        assert client.post("/residents/activate/manager-token").json()["roles"] == ["manager"]

    def test_token_works_only_once(self, client, make_resident):
        self.invited(make_resident)

        assert client.post("/residents/activate/invite-token").status_code == 200
        assert client.post("/residents/activate/invite-token").status_code == 404

    def test_unknown_token(self, client):
        assert client.post("/residents/activate/nope").status_code == 404

    def test_expired_invitation(self, client, db, make_resident):
        resident = self.invited(make_resident, expires=datetime.utcnow() - timedelta(seconds=1))

        response = client.post("/residents/activate/invite-token")

        assert response.status_code == 400
        assert reload(db, resident.id).status == ResidentStatus.INVITED


class TestResidencyLifecycle:
    """Households, main member, termination, non-overlapping occupancies and read-only after move-out."""

    def test_first_resident_at_address_is_main_member_with_start_date(self, user):
        response = user.post("/residents/", json=new_resident(residency_start_date="2026-03-01"))

        assert response.status_code == 200
        body = response.json()
        assert body["household_id"] is not None
        assert body["is_main_member"] is True
        assert body["residency_start_date"] == "2026-03-01"
        assert body["residency_end_date"] is None

    def test_cannot_add_second_active_household_at_same_address(self, user):
        first = user.post("/residents/", json=new_resident(email="first@example.com", residency_start_date="2026-01-01"))
        second = user.post("/residents/", json=new_resident(email="second@example.com", residency_start_date="2026-06-01"))

        assert first.status_code == 200
        assert second.status_code == 409
        assert "Terminate the current residency first" in second.json()["detail"]

    def test_manager_adds_household_member_inheriting_location_and_dates(self, user, outbox):
        head = user.post("/residents/", json=new_resident(email="head@example.com", residency_start_date="2026-02-01")).json()

        member = user.post(
            f"/households/{head['household_id']}/members",
            json={"full_name": "Partner", "email": "partner@example.com"},
        )

        assert member.status_code == 200
        body = member.json()
        assert body["household_id"] == head["household_id"]
        assert body["is_main_member"] is False
        assert body["household_head_id"] == head["id"]
        assert body["location_id"] == head["location_id"]
        assert body["residency_start_date"] == "2026-02-01"
        assert outbox[-1]["recipient"] == "partner@example.com"

    def test_terminating_residency_sets_end_date_for_whole_household_and_allows_next_resident(self, user):
        head = user.post("/residents/", json=new_resident(email="old@example.com", residency_start_date="2026-01-01")).json()
        member = user.post(
            f"/households/{head['household_id']}/members",
            json={"full_name": "Partner", "email": "partner@example.com"},
        ).json()

        terminated = user.put(f"/households/{head['household_id']}/termination", json={"end_date": "2026-06-30"})
        assert terminated.status_code == 200
        assert {m["email"]: m["residency_end_date"] for m in terminated.json()} == {
            "old@example.com": "2026-06-30",
            "partner@example.com": "2026-06-30",
        }

        # Same-day or earlier start date is rejected.
        overlap = user.post("/residents/", json=new_resident(email="new@example.com", residency_start_date="2026-06-30"))
        assert overlap.status_code == 409

        # Starting the day after end_date succeeds in a new household.
        next_res = user.post("/residents/", json=new_resident(email="new@example.com", residency_start_date="2026-07-01"))
        assert next_res.status_code == 200
        body = next_res.json()
        assert body["household_id"] != head["household_id"]
        assert body["is_main_member"] is True
        assert body["residency_start_date"] == "2026-07-01"
        assert body["residency_end_date"] is None

    def test_cannot_clear_or_extend_end_date_into_scheduled_next_household(self, user):
        first = user.post("/residents/", json=new_resident(email="old@example.com", residency_start_date="2026-01-01")).json()
        assert user.put(f"/households/{first['household_id']}/termination", json={"end_date": "2026-06-30"}).status_code == 200
        assert user.post("/residents/", json=new_resident(email="new@example.com", residency_start_date="2026-07-01")).status_code == 200

        # Cannot clear end date once a successor is scheduled.
        assert user.put(f"/households/{first['household_id']}/termination", json={"end_date": None}).status_code == 409
        # Cannot extend onto or past successor's start date.
        assert user.put(f"/households/{first['household_id']}/termination", json={"end_date": "2026-07-01"}).status_code == 409
        # Shortening is fine.
        assert user.put(f"/households/{first['household_id']}/termination", json={"end_date": "2026-06-15"}).status_code == 200

    def test_cannot_terminate_before_start_date(self, user):
        head = user.post("/residents/", json=new_resident(email="old@example.com", residency_start_date="2026-05-01")).json()
        response = user.put(f"/households/{head['household_id']}/termination", json={"end_date": "2026-04-30"})
        assert response.status_code == 400

    def test_manager_retains_management_access_after_residency_ends(self, login_as, make_resident):
        yesterday = local_today() - timedelta(days=1)
        boss = make_resident(
            email="boss@example.com", roles="manager,resident", **HOME,
            residency_start_date=yesterday - timedelta(days=30), residency_end_date=yesterday,
        )
        client = login_as(boss)

        assert client.get("/residents/").status_code == 200
        validated = client.get("/auth/validate", params={"flow": "management"}).json()
        assert validated["residency_state"] == "ended"

    def test_ended_household_cannot_invite_new_members(self, user, login_as, make_resident):
        yesterday = local_today() - timedelta(days=1)
        head = make_resident(
            email="old@example.com", roles="resident", **HOME,
            residency_start_date=yesterday - timedelta(days=30), residency_end_date=yesterday,
        )

        # Neither the resident nor a manager can add members to an ended household.
        assert login_as(head).post("/residents/household-members", json={"full_name": "Late", "email": "late@example.com"}).status_code == 403
        assert user.post(f"/households/{head.household_id}/members", json={"full_name": "Late", "email": "late@example.com"}).status_code == 400

    def test_upcoming_main_member_can_invite_household_members_before_start_date(self, login_as, make_resident):
        tomorrow = local_today() + timedelta(days=1)
        head = make_resident(email="soon@example.com", roles="resident", **HOME, residency_start_date=tomorrow)

        response = login_as(head).post("/residents/household-members", json={"full_name": "Partner", "email": "partner@example.com"})
        assert response.status_code == 200
        assert response.json()["residency_state"] == "upcoming"
