"""Cards: registering, renaming, and the refused-card flow behind "add as my card"."""
from datetime import datetime, timedelta

import constants
from models import Card, RefusedCard, ResidentStatus
from onboarding import offboard_expired_cards
from tariff import local_today


class TestAccess:
    def test_card_endpoints_need_a_login(self, client):
        assert client.get("/cards/").status_code == 401
        assert client.get("/cards/my_cards").status_code == 401
        assert client.get("/cards/refused").status_code == 401
        assert client.post("/cards/add_card/CP1").status_code == 401
        assert client.put("/cards/04AABBCC/name", json={"name": "x"}).status_code == 401
        assert client.put("/cards/04AABBCC/enabled", json={"enabled": False}).status_code == 401


class TestRoles:
    """Managing cards is for managers. Only a resident can charge, so only a resident has cards of their own."""

    def test_listing_and_registering_cards_is_for_managers(self, login_as, make_resident):
        only_resident = login_as(make_resident(email="anna@example.com", roles="resident"))

        assert only_resident.get("/cards/").status_code == 403
        assert only_resident.post("/cards/", json={"rfid": "04AABBCC", "name": "x", "resident_id": 1}).status_code == 403

    def test_a_manager_who_is_not_a_resident_cannot_add_a_card_or_rename_one(self, login_as, make_resident, make_refused_card):
        boss = login_as(make_resident(email="boss@example.com", roles="manager"))
        make_refused_card("AAAA0001", station_id="CP1")

        assert boss.post("/cards/add_card/CP1").status_code == 403
        assert boss.put("/cards/AAAA0001/name", json={"name": "x"}).status_code == 403

    def test_a_manager_who_is_not_a_resident_has_no_cards(self, login_as, make_resident):
        boss = login_as(make_resident(email="boss@example.com", roles="manager"))

        assert boss.get("/cards/my_cards").json() == {"cards": []}

    def test_a_resident_who_is_not_a_manager_adds_and_renames_their_own_cards(self, login_as, make_resident, make_refused_card):
        anna = login_as(make_resident(email="anna@example.com", roles="resident"))
        make_refused_card("AAAA0001", station_id="CP1")

        assert anna.post("/cards/add_card/CP1").status_code == 200
        assert anna.put("/cards/AAAA0001/name", json={"name": "Tesla"}).status_code == 200
        assert anna.get("/cards/my_cards").json()["cards"][0]["name"] == "Tesla"


class TestRegistering:
    def test_register_a_card(self, user, me, db):
        response = user.post("/cards/", json={"rfid": "04AABBCC", "name": "Tesla", "resident_id": me.id})

        assert response.status_code == 200
        assert response.json() == {"rfid": "04AABBCC", "name": "Tesla", "resident_id": me.id, "enabled": True}
        assert db.get(Card, "04AABBCC").name == "Tesla"

    def test_list_cards(self, user, me, make_card, make_resident):
        make_card(me, "04AABBCC")
        make_card(make_resident(email="other@example.com"), "04DDEEFF")

        assert {card["rfid"] for card in user.get("/cards/").json()} == {"04AABBCC", "04DDEEFF"}

    def test_my_cards_are_only_mine(self, user, me, make_card, make_resident):
        make_card(me, "04AABBCC", "Tesla")
        make_card(make_resident(email="other@example.com"), "04DDEEFF")

        cards = user.get("/cards/my_cards").json()["cards"]

        assert [(card["rfid"], card["name"]) for card in cards] == [("04AABBCC", "Tesla")]


class TestRenaming:
    def test_rename_own_card(self, user, me, make_card, db):
        make_card(me, "04AABBCC", "Old")

        response = user.put("/cards/04AABBCC/name", json={"name": "Nissan Leaf"})

        assert response.status_code == 200
        assert response.json()["name"] == "Nissan Leaf"
        db.expire_all()
        assert db.get(Card, "04AABBCC").name == "Nissan Leaf"

    def test_cannot_rename_the_card_of_someone_else(self, user, make_card, make_resident, db):
        make_card(make_resident(email="other@example.com"), "04DDEEFF", "Theirs")

        response = user.put("/cards/04DDEEFF/name", json={"name": "Mine now"})

        assert response.status_code == 404
        assert db.get(Card, "04DDEEFF").name == "Theirs"

    def test_unknown_card(self, user):
        assert user.put("/cards/NOPE/name", json={"name": "x"}).status_code == 404


class TestRefusedCards:
    def test_none_refused_is_a_404(self, user):
        assert user.get("/cards/refused").status_code == 404

    def test_lists_recent_refusals_newest_first(self, user, make_refused_card):
        make_refused_card("AAAA0001", age=timedelta(minutes=3))
        make_refused_card("AAAA0002", age=timedelta(minutes=1))

        refused = user.get("/cards/refused").json()["refused_cards"]

        assert [item["rfid"] for item in refused] == ["AAAA0002", "AAAA0001"]
        assert set(refused[0]) == {"id", "rfid", "station_id", "created"}

    def test_refusals_older_than_five_minutes_are_not_listed(self, user, make_refused_card):
        make_refused_card("OLD00001", age=timedelta(minutes=6))

        assert user.get("/cards/refused").status_code == 404

    def test_the_same_card_tried_twice_is_listed_twice(self, user, make_refused_card):
        # The resident UI removes these duplicates itself.
        make_refused_card("AAAA0001", age=timedelta(seconds=30))
        make_refused_card("AAAA0001", age=timedelta(seconds=10))

        assert len(user.get("/cards/refused").json()["refused_cards"]) == 2

    def test_add_the_last_refused_card_of_a_station_as_my_card(self, user, me, db, make_refused_card):
        make_refused_card("OTHERSTN", station_id="CP2")
        make_refused_card("AAAA0001", station_id="CP1", age=timedelta(minutes=2))
        refused_id = make_refused_card("AAAA0002", station_id="CP1", age=timedelta(minutes=1)).id

        response = user.post("/cards/add_card/CP1")

        assert response.status_code == 200
        body = response.json()
        assert {key: body[key] for key in ("rfid", "name", "resident_id", "enabled")} == {
            "rfid": "AAAA0002", "name": "AAAA0002", "resident_id": me.id, "enabled": True,
        }
        assert body["onboarding_expires_at"] is not None
        db.expire_all()
        assert db.get(Card, "AAAA0002").resident_id == me.id
        assert db.get(RefusedCard, refused_id) is None
        assert db.query(RefusedCard).filter_by(rfid="AAAA0001").count() == 1

    def test_nothing_to_add_without_a_refusal_at_that_station(self, user, make_refused_card):
        make_refused_card("AAAA0001", station_id="CP2")

        assert user.post("/cards/add_card/CP1").status_code == 404


class TestOnboardingTrial:
    """A card that a resident adds from the portal must be used for a charge within 10 minutes, or it is offboarded."""

    def add_card(self, user, make_refused_card, rfid="AAAA0001"):
        make_refused_card(rfid, station_id="CP1")
        return user.post("/cards/add_card/CP1")

    def test_an_added_card_has_ten_minutes_to_start_charging(self, user, make_refused_card):
        before = datetime.utcnow()

        response = self.add_card(user, make_refused_card)

        expires = datetime.fromisoformat(response.json()["onboarding_expires_at"])
        assert timedelta(minutes=9, seconds=55) <= expires - before <= timedelta(minutes=10, seconds=5)
        assert user.get("/cards/my_cards").json()["cards"][0]["onboarding_expires_at"] == response.json()["onboarding_expires_at"]

    def test_a_card_registered_by_management_is_not_on_trial(self, user, me, make_card):
        make_card(me, "04AABBCC")

        assert user.get("/cards/my_cards").json()["cards"][0]["onboarding_expires_at"] is None

    def test_a_card_that_is_not_used_in_time_is_offboarded(self, user, make_refused_card, db):
        self.add_card(user, make_refused_card)
        db.get(Card, "AAAA0001").onboarding_expires_at = datetime.utcnow() - timedelta(seconds=1)
        db.commit()

        assert user.get("/cards/my_cards").json() == {"cards": []}
        db.expire_all()
        assert db.get(Card, "AAAA0001") is None

    def test_a_card_that_is_offboarded_can_be_added_again_when_it_is_refused_again(self, user, client, api_key_headers, make_refused_card, db):
        self.add_card(user, make_refused_card)
        db.get(Card, "AAAA0001").onboarding_expires_at = datetime.utcnow() - timedelta(seconds=1)
        db.commit()

        tap = client.get("/cards/authenticate/AAAA0001", params={"station_id": "CP1"}, headers=api_key_headers)

        assert tap.status_code == 404
        assert db.query(RefusedCard).filter_by(rfid="AAAA0001").count() == 1
        assert user.post("/cards/add_card/CP1").status_code == 200

    def test_the_card_works_at_the_station_within_the_ten_minutes(self, user, client, api_key_headers, me, make_refused_card):
        self.add_card(user, make_refused_card)

        response = client.get("/cards/authenticate/AAAA0001", params={"station_id": "CP1"}, headers=api_key_headers)

        assert response.json() == {"resident_id": me.id}

    def test_a_card_that_started_a_charge_stays_and_is_no_longer_on_trial(self, user, make_refused_card, make_transaction, db):
        self.add_card(user, make_refused_card)
        make_transaction(db.get(Card, "AAAA0001"), logs=[(0, 7.0, 1.0)])
        db.get(Card, "AAAA0001").onboarding_expires_at = datetime.utcnow() - timedelta(minutes=5)
        db.commit()

        cards = user.get("/cards/my_cards").json()["cards"]

        assert [(card["rfid"], card["onboarding_expires_at"]) for card in cards] == [("AAAA0001", None)]

    def test_a_card_that_started_a_charge_is_off_trial_even_before_the_time_is_up(self, user, make_refused_card, make_transaction, db):
        self.add_card(user, make_refused_card)
        make_transaction(db.get(Card, "AAAA0001"), logs=[(0, 7.0, 1.0)])

        assert user.get("/cards/my_cards").json()["cards"][0]["onboarding_expires_at"] is None

    def test_the_background_cleanup_offboards_cards_that_are_not_used(self, user, make_refused_card, db):
        self.add_card(user, make_refused_card)
        expires = db.get(Card, "AAAA0001").onboarding_expires_at

        assert offboard_expired_cards(db, now=expires - timedelta(seconds=1)) == []
        assert offboard_expired_cards(db, now=expires) == ["AAAA0001"]
        assert db.get(Card, "AAAA0001") is None


class TestStationAuthentication:
    """What the station asks the API: is this card known?"""

    def test_known_card(self, client, api_key_headers, me, make_card):
        make_card(me, "04AABBCC")

        response = client.get("/cards/authenticate/04AABBCC", params={"station_id": "CP1"}, headers=api_key_headers)

        assert response.status_code == 200
        assert response.json() == {"resident_id": me.id}

    def test_the_card_of_a_manager_who_is_not_a_resident_is_refused(self, client, api_key_headers, make_resident, make_card, db):
        make_card(make_resident(email="boss@example.com", roles="manager"), "04AABBCC")

        response = client.get("/cards/authenticate/04AABBCC", params={"station_id": "CP1"}, headers=api_key_headers)

        assert response.status_code == 404
        assert db.query(RefusedCard).count() == 0  # the card is known, so it cannot be claimed as new

    def test_the_card_of_a_resident_who_has_not_activated_yet_is_refused(self, client, api_key_headers, make_resident, make_card):
        invited = make_resident(email="new@example.com", roles="resident", status=ResidentStatus.INVITED)
        make_card(invited, "04AABBCC")

        response = client.get("/cards/authenticate/04AABBCC", params={"station_id": "CP1"}, headers=api_key_headers)

        assert response.status_code == 404

    def test_the_card_of_a_household_member_is_accepted(self, client, api_key_headers, me, make_resident, make_card):
        member = make_resident(email="member@example.com", roles="resident", household_head_id=me.id)
        make_card(member, "04AABBCC")

        response = client.get("/cards/authenticate/04AABBCC", params={"station_id": "CP1"}, headers=api_key_headers)

        assert response.json() == {"resident_id": member.id}

    def test_unknown_card_is_refused_and_remembered(self, client, api_key_headers, db):
        response = client.get("/cards/authenticate/DEADBEEF", params={"station_id": "CP1"}, headers=api_key_headers)

        assert response.status_code == 404
        refused = db.query(RefusedCard).one()
        assert (refused.rfid, refused.station_id) == ("DEADBEEF", "CP1")

    def test_needs_the_api_key(self, client):
        assert client.get("/cards/authenticate/04AABBCC", params={"station_id": "CP1"}).status_code == 403
        wrong = client.get("/cards/authenticate/04AABBCC", params={"station_id": "CP1"}, headers={"X-API-Key": "wrong"})
        assert wrong.status_code == 403

    def test_refuses_everybody_when_no_key_is_configured(self, client, monkeypatch, api_key_headers):
        monkeypatch.setattr(constants, "API_KEY", None)

        assert client.get("/cards/authenticate/04AABBCC", params={"station_id": "CP1"}, headers=api_key_headers).status_code == 403
        assert client.get("/cards/authenticate/04AABBCC", params={"station_id": "CP1"}, headers={"X-API-Key": ""}).status_code == 403

    def test_the_old_published_key_does_not_work(self, client):
        response = client.get("/cards/authenticate/04AABBCC", params={"station_id": "CP1"}, headers={"X-API-Key": "your-secure-api-key"})

        assert response.status_code == 403

class TestSwitchingCardsOff:
    """A manager can switch a card off, for example a lost one. It stays registered but cannot charge."""

    def test_cards_are_on_when_registered(self, user, me, make_card):
        make_card(me, "04AABBCC")

        assert user.get("/cards/").json()[0]["enabled"] is True
        assert user.get("/cards/my_cards").json()["cards"][0]["enabled"] is True

    def test_a_manager_switches_a_card_off_and_on_again(self, user, me, make_card, db):
        make_card(me, "04AABBCC")

        off = user.put("/cards/04AABBCC/enabled", json={"enabled": False})
        assert (off.status_code, off.json()["enabled"]) == (200, False)
        assert db.get(Card, "04AABBCC").enabled is False
        assert user.get("/cards/").json()[0]["enabled"] is False

        on = user.put("/cards/04AABBCC/enabled", json={"enabled": True})
        assert on.json()["enabled"] is True
        db.expire_all()
        assert db.get(Card, "04AABBCC").enabled is True

    def test_it_is_for_managers_only_so_the_owner_cannot_switch_the_card_back_on(self, login_as, make_resident, make_card):
        owner = make_resident(email="anna@example.com", roles="resident")
        make_card(owner, "04AABBCC")

        assert login_as(owner).put("/cards/04AABBCC/enabled", json={"enabled": True}).status_code == 403

    def test_unknown_card(self, user):
        assert user.put("/cards/NOPE/enabled", json={"enabled": False}).status_code == 404

    def test_the_station_refuses_a_card_that_is_off_without_remembering_it_as_new(
        self, user, client, api_key_headers, me, make_card, db
    ):
        make_card(me, "04AABBCC")
        user.put("/cards/04AABBCC/enabled", json={"enabled": False})

        response = client.get("/cards/authenticate/04AABBCC", params={"station_id": "CP1"}, headers=api_key_headers)

        assert response.status_code == 404
        assert db.query(RefusedCard).count() == 0

    def test_the_station_accepts_the_card_again_when_it_is_switched_on(self, user, client, api_key_headers, me, make_card):
        make_card(me, "04AABBCC")
        user.put("/cards/04AABBCC/enabled", json={"enabled": False})
        user.put("/cards/04AABBCC/enabled", json={"enabled": True})

        response = client.get("/cards/authenticate/04AABBCC", params={"station_id": "CP1"}, headers=api_key_headers)

        assert response.json() == {"resident_id": me.id}

    def test_other_cards_of_the_resident_keep_working(self, user, client, api_key_headers, me, make_card):
        make_card(me, "04AABBCC")
        make_card(me, "04DDEEFF")
        user.put("/cards/04AABBCC/enabled", json={"enabled": False})

        other = client.get("/cards/authenticate/04DDEEFF", params={"station_id": "CP1"}, headers=api_key_headers)

        assert other.status_code == 200

    def test_a_registered_card_is_not_offered_as_a_refused_card_to_add(self, user, me, make_card, make_refused_card):
        make_card(me, "04AABBCC")
        make_refused_card("04AABBCC", station_id="CP1")

        assert user.get("/cards/refused").status_code == 404

    def test_a_registered_card_cannot_be_added_again(self, user, me, make_card, make_refused_card):
        make_card(me, "04AABBCC")
        make_refused_card("04AABBCC", station_id="CP1")

        assert user.post("/cards/add_card/CP1").status_code == 409


class TestResidencyDateWindowOnCards:
    def test_upcoming_resident_cannot_charge_or_add_cards(self, client, login_as, api_key_headers, make_resident, make_card, make_refused_card):
        tomorrow = local_today() + timedelta(days=1)
        upcoming = make_resident(email="soon@example.com", roles="resident", residency_start_date=tomorrow)
        make_card(upcoming, "04UP0001")
        make_refused_card("04NEW001", station_id="CP1")

        assert client.get("/cards/authenticate/04UP0001", params={"station_id": "CP1"}, headers=api_key_headers).status_code == 404
        assert login_as(upcoming).post("/cards/add_card/CP1").status_code == 403

    def test_ended_resident_cannot_charge_add_or_rename_cards_but_can_view_them(
        self, client, login_as, api_key_headers, make_resident, make_card, make_refused_card
    ):
        yesterday = local_today() - timedelta(days=1)
        ended = make_resident(
            email="gone@example.com", roles="resident",
            residency_start_date=yesterday - timedelta(days=30), residency_end_date=yesterday,
        )
        make_card(ended, "04OLD001", "Old Car")
        make_refused_card("04NEW002", station_id="CP1")

        assert client.get("/cards/authenticate/04OLD001", params={"station_id": "CP1"}, headers=api_key_headers).status_code == 404
        portal = login_as(ended)
        assert portal.post("/cards/add_card/CP1").status_code == 403
        assert portal.put("/cards/04OLD001/name", json={"name": "Renamed"}).status_code == 403
        assert portal.get("/cards/my_cards").json()["cards"][0]["rfid"] == "04OLD001"

    def test_resident_on_end_date_can_still_charge(self, client, api_key_headers, make_resident, make_card):
        today = local_today()
        ending = make_resident(
            email="ending@example.com", roles="resident",
            residency_start_date=today - timedelta(days=10), residency_end_date=today,
        )
        make_card(ending, "04END001")

        assert client.get("/cards/authenticate/04END001", params={"station_id": "CP1"}, headers=api_key_headers).status_code == 200