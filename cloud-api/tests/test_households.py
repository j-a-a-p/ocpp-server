"""The household overview of the management portal: the list, the summary numbers, the changes and editing."""
from datetime import datetime, timedelta

from models import Household, Resident
from tariff import local_today

HOME = {"street_name": "Hoofdstraat", "house_number": "12", "zip_code": "1234 AB", "city": "Utrecht"}


def days_from_today(days: int):
    return local_today() + timedelta(days=days)


def household_at(make_resident, number, start=None, end=None, email=None, **extra):
    """An active main member of a new household at Hoofdstraat <number>."""
    address = {**HOME, "house_number": str(number)}
    return make_resident(
        email=email or f"h{number}@example.com", full_name=f"Family {number}", roles="resident",
        residency_start_date=start, residency_end_date=end, **address, **extra,
    )


class TestList:
    def test_lists_households_with_members_state_and_charging(self, user, make_resident, make_card, make_transaction):
        main = household_at(make_resident, 2, start=days_from_today(-100))
        make_resident(email="partner@example.com", full_name="Partner", roles="resident", household_id=main.household_id)
        household_at(make_resident, 1, start=days_from_today(-100), end=days_from_today(-10))
        household_at(make_resident, 3, start=days_from_today(10))
        make_transaction(make_card(main, rfid="AA"), logs=[(0, 7, 5.0)], started=datetime.utcnow() - timedelta(days=2))

        households = user.get("/households/").json()

        # By location; the manager of the `user` fixture has a household too (only a description, so last).
        by_number = {h["location"]["house_number"]: h for h in households}
        assert [h["location"]["label"] for h in households[:3]] == ["Hoofdstraat 1", "Hoofdstraat 2", "Hoofdstraat 3"]
        assert by_number["1"]["state"] == "ended"
        assert by_number["2"]["state"] == "active"
        assert by_number["3"]["state"] == "upcoming"
        assert [m["full_name"] for m in by_number["2"]["members"]] == ["Family 2", "Partner"]
        assert by_number["2"]["members"][0]["is_main_member"] is True
        assert by_number["2"]["members"][0]["status"] == "active"
        assert by_number["2"]["charging"] is True
        assert by_number["2"]["last_charged_at"] is not None
        assert by_number["1"]["charging"] is False
        assert by_number["1"]["last_charged_at"] is None

    def test_a_charge_of_any_member_counts_for_the_household(self, user, make_resident, make_card, make_transaction):
        main = household_at(make_resident, 2, start=days_from_today(-100))
        partner = make_resident(email="partner@example.com", roles="resident", household_id=main.household_id)
        make_transaction(make_card(partner, rfid="PARTNER"), logs=[(0, 7, 5.0)], started=datetime.utcnow() - timedelta(days=1))

        household = next(h for h in user.get("/households/").json() if h["id"] == main.household_id)

        assert household["charging"] is True

    def test_an_old_charge_or_a_failed_start_is_not_charging(self, user, make_resident, make_card, make_transaction):
        old = household_at(make_resident, 1, start=days_from_today(-100))
        failed = household_at(make_resident, 2, start=days_from_today(-100))
        make_transaction(make_card(old, rfid="OLD"), logs=[(0, 7, 5.0)], started=datetime.utcnow() - timedelta(days=40))
        make_transaction(make_card(failed, rfid="FAILED"), final_energy_kwh=0, started=datetime.utcnow() - timedelta(days=1))

        households = {h["location"]["house_number"]: h for h in user.get("/households/").json()}

        assert households["1"]["charging"] is False
        assert households["1"]["last_charged_at"] is not None
        assert households["2"]["charging"] is False
        assert households["2"]["last_charged_at"] is None


class TestSummary:
    def test_counts_the_households(self, user, make_resident, make_card, make_transaction):
        busy = household_at(make_resident, 1, start=days_from_today(-100))
        household_at(make_resident, 2, start=days_from_today(-100))
        household_at(make_resident, 3, start=days_from_today(-100), end=days_from_today(-1))
        household_at(make_resident, 4, start=days_from_today(5))
        make_transaction(make_card(busy, rfid="AA"), logs=[(0, 7, 5.0)], started=datetime.utcnow() - timedelta(days=29))

        summary = user.get("/households/summary").json()

        # The household of the logged in manager (no dates) is active as well.
        assert summary["active_households"] == 3
        assert summary["upcoming_households"] == 1
        assert summary["ended_households"] == 1
        assert summary["charging_households"] == 1
        assert summary["activity_days"] == 30
        assert summary["change_window_days"] == 30

    def test_charges_are_counted_once_per_household(self, user, make_resident, make_card, make_transaction):
        main = household_at(make_resident, 1, start=days_from_today(-100))
        for index in range(3):
            make_transaction(make_card(main, rfid=f"C{index}"), logs=[(0, 7, 5.0)], started=datetime.utcnow() - timedelta(days=index))

        assert user.get("/households/summary").json()["charging_households"] == 1

    def test_lists_the_starts_and_ends_within_30_days_in_date_order(self, user, make_resident):
        household_at(make_resident, 1, start=days_from_today(-200), end=days_from_today(-30))  # ended 30 days ago: in
        household_at(make_resident, 2, start=days_from_today(-200), end=days_from_today(-31))  # 31 days ago: out
        household_at(make_resident, 3, start=days_from_today(-200), end=days_from_today(30))  # in 30 days: in
        household_at(make_resident, 4, start=days_from_today(31))  # in 31 days: out
        household_at(make_resident, 5, start=days_from_today(3), email="five@example.com")
        household_at(make_resident, 6, start=days_from_today(-5), end=days_from_today(20))  # both in
        household_at(make_resident, 7, start=days_from_today(-200))  # nothing changes

        changes = user.get("/households/summary").json()["changes"]

        assert [(c["location"], c["change"]) for c in changes] == [
            ("Hoofdstraat 1", "ends"),
            ("Hoofdstraat 6", "starts"),
            ("Hoofdstraat 5", "starts"),
            ("Hoofdstraat 6", "ends"),
            ("Hoofdstraat 3", "ends"),
        ]
        assert changes[0]["date"] == days_from_today(-30).isoformat()
        assert changes[0]["main_member_name"] == "Family 1"
        assert changes[0]["member_count"] == 1

    def test_the_location_includes_the_suffix_and_the_description(self, user, make_resident):
        household_at(make_resident, 8, start=days_from_today(2), house_number_suffix="B")
        make_resident(email="unit@example.com", roles="resident", description="Unit A", residency_start_date=days_from_today(3))

        changes = user.get("/households/summary").json()["changes"]

        assert [change["location"] for change in changes] == ["Hoofdstraat 8 B", "Unit A"]

    def test_without_households(self, user, db):
        db.query(Resident).update({Resident.household_id: None, Resident.is_main_member: False})
        db.query(Household).delete()
        db.commit()

        summary = user.get("/households/summary").json()

        assert summary["active_households"] == 0
        assert summary["charging_households"] == 0
        assert summary["changes"] == []


class TestEditing:
    def body(self, location, **changes):
        return {"location_id": location.id, "start_date": "2026-01-01", "end_date": None, **changes}

    def test_changes_location_and_dates(self, user, make_resident, make_location):
        main = household_at(make_resident, 1, start=days_from_today(-100))
        kerkstraat = make_location("Kerkstraat", "3", "A", description="Unit B")

        response = user.put(
            f"/households/{main.household_id}",
            json=self.body(kerkstraat, start_date="2026-02-01", end_date="2026-12-31"),
        )

        assert response.status_code == 200
        body = response.json()
        assert body["location_id"] == kerkstraat.id
        assert body["location"]["label"] == "Kerkstraat 3 A, Unit B"
        assert (body["start_date"], body["end_date"]) == ("2026-02-01", "2026-12-31")
        assert [m["email"] for m in body["members"]] == ["h1@example.com"]
        # The resident sees the new location through the household.
        assert user.get(f"/residents/{main.id}").json()["location_id"] == kerkstraat.id

    def test_clears_the_end_date(self, user, make_resident, make_location):
        main = household_at(make_resident, 1, start=days_from_today(-100), end=days_from_today(10))

        response = user.put(f"/households/{main.household_id}", json=self.body(main.location, end_date=None))

        assert response.status_code == 200
        assert response.json()["end_date"] is None

    def test_refuses_a_second_open_residency_at_a_location(self, user, make_resident):
        first = household_at(make_resident, 1, start=days_from_today(-100))
        other = household_at(make_resident, 2, start=days_from_today(-100))

        response = user.put(f"/households/{other.household_id}", json=self.body(first.location, start_date="2026-06-01"))

        assert response.status_code == 409
        assert "already has an active resident" in response.json()["detail"]

    def test_two_units_at_one_address_can_both_be_occupied(self, user, make_resident, make_location):
        household_at(make_resident, 1, start=days_from_today(-100))
        other = household_at(make_resident, 2, start=days_from_today(-100))
        unit = make_location("Hoofdstraat", "1", description="Unit B")

        assert user.put(f"/households/{other.household_id}", json=self.body(unit, start_date="2026-06-01")).status_code == 200

    def test_refuses_an_end_date_before_the_start_date(self, user, make_resident):
        main = household_at(make_resident, 1, start=days_from_today(-100))

        response = user.put(f"/households/{main.household_id}", json=self.body(main.location, start_date="2026-05-01", end_date="2026-04-30"))

        assert response.status_code == 400

    def test_a_household_needs_a_known_location(self, user, make_resident):
        main = household_at(make_resident, 1, start=days_from_today(-100))

        assert user.put(f"/households/{main.household_id}", json={"start_date": "2026-01-01"}).status_code == 422
        assert user.put(f"/households/{main.household_id}", json={"location_id": 9999}).status_code == 404

    def test_unknown_household(self, user, make_location):
        assert user.put("/households/9999", json=self.body(make_location("Hoofdstraat", "1"))).status_code == 404
