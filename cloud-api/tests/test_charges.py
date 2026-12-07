"""Charge transactions and power logs: what residents and the management portal read."""
from datetime import datetime, timedelta

from crud import calculate_power_log_costs
from models import ChargeTransaction, ChargeTransactionProfile, PowerLog

# The migrations start with a price of 0.30 per kWh (normaal) and 0.29 (dal: weekend and 21:00-07:00 Dutch time).
DEFAULT_PRICE = 0.30
DAL_PRICE = 0.29

# Dutch winter time (UTC+1) applies on these days; 2026-11-02 is a Monday.
MONDAY_AFTERNOON = datetime(2026, 11, 2, 12, 0)


class TestMyTransactions:
    def test_needs_a_login(self, client):
        assert client.get("/charge-transactions/my-transactions").status_code == 401

    def test_no_cards_means_no_charges(self, user):
        assert user.get("/charge-transactions/my-transactions").json() == []

    def test_only_my_charges_newest_first_with_the_name_of_the_card(
        self, user, me, make_card, make_transaction, make_resident
    ):
        mine = make_card(me, "04AABBCC", "Tesla")
        theirs = make_card(make_resident(email="other@example.com"), "04DDEEFF", "Other car")
        first = make_transaction(mine, [(0, 7.0, 1.0)])
        make_transaction(theirs, [(0, 7.0, 1.0)])
        second = make_transaction(mine, [(0, 11.0, 2.0)], station_id="CP2")

        charges = user.get("/charge-transactions/my-transactions").json()

        assert [charge["id"] for charge in charges] == [second.id, first.id]
        assert charges[0]["card_name"] == "Tesla"
        assert charges[0]["station_id"] == "CP2"

    def test_power_logs_carry_the_cost_of_the_energy_since_the_previous_log(self, user, me, make_card, make_transaction):
        card = make_card(me)
        make_transaction(card, [(0, 7.0, 1.0), (5, 7.0, 3.0), (10, 7.0, 6.0)], final_energy_kwh=6.0, started=MONDAY_AFTERNOON)

        logs = user.get("/charge-transactions/my-transactions").json()[0]["power_logs"]

        assert [log["energy_kwh"] for log in logs] == [1.0, 3.0, 6.0]
        assert [round(log["delta_power_cost"], 4) for log in logs] == [0.30, 0.60, 0.90]
        assert {log["kwh_rate"] for log in logs} == {DEFAULT_PRICE}

    def test_pagination(self, user, me, make_card, make_transaction):
        card = make_card(me)
        for _ in range(3):
            make_transaction(card, [(0, 7.0, 1.0)])

        assert len(user.get("/charge-transactions/my-transactions", params={"limit": 2}).json()) == 2
        assert len(user.get("/charge-transactions/my-transactions", params={"skip": 2}).json()) == 1


class TestAllTransactionsForManagement:
    """What the management Charges page reads: every charge with the name of the resident."""

    def test_needs_a_login(self, client):
        assert client.get("/charge-transactions/all").status_code == 401

    def test_lists_every_charge_newest_first_with_the_resident_and_the_cost(
        self, user, me, make_card, make_transaction, make_resident
    ):
        other = make_resident(email="other@example.com", full_name="Other Person")
        older = make_transaction(make_card(me, "04AABBCC"), [(0, 7.0, 2.0)], started=datetime(2026, 11, 1, 10, 0))
        newer = make_transaction(make_card(other, "04DDEEFF"), [(0, 7.0, 1.0), (5, 7.0, 4.0)], started=datetime(2026, 11, 2, 10, 0))

        charges = user.get("/charge-transactions/all").json()

        assert [charge["id"] for charge in charges] == [newer.id, older.id]
        assert [charge["resident_name"] for charge in charges] == ["Other Person", "Me Myself"]
        assert charges[0]["created"] == "2026-11-02T10:00:00"
        assert charges[0]["final_energy_kwh"] == 4.0
        # 1 kWh for the first log and 3 kWh more for the second, at 0.30.
        assert round(charges[0]["total_cost"], 4) == 1.20
        assert "power_logs" not in charges[0]

    def test_a_charge_carries_the_location_of_its_resident_for_grouping(
        self, user, make_card, make_transaction, make_resident
    ):
        anna = make_resident(
            email="anna@example.com", full_name="Anna Head", roles="resident", street_name="Hoofdstraat", house_number="12",
            house_number_suffix="A", zip_code="3511 AB", city="Utrecht",
            residency_start_date=datetime(2026, 1, 1).date(), residency_end_date=datetime(2026, 6, 30).date(),
        )
        bob = make_resident(email="bob@example.com", full_name="Bob Member", roles="resident", household_head_id=anna.id)
        make_transaction(make_card(bob), [(0, 7.0, 1.0)])

        charge = user.get("/charge-transactions/all").json()[0]

        assert charge["location_id"] == anna.location_id
        assert charge["location"] == {
            "id": anna.location_id, "street_name": "Hoofdstraat", "house_number": "12", "house_number_suffix": "A",
            "zip_code": "3511 AB", "city": "Utrecht", "description": None, "label": "Hoofdstraat 12 A",
        }
        assert charge["household_id"] == anna.household_id
        assert charge["main_resident_name"] == "Anna Head"
        assert charge["main_resident_email"] == "anna@example.com"
        assert charge["residency_start_date"] == "2026-01-01"
        assert charge["residency_end_date"] == "2026-06-30"

    def test_a_location_can_be_just_a_description(self, user, me, make_card, make_transaction):
        make_transaction(make_card(me), [(0, 7.0, 1.0)])

        charge = user.get("/charge-transactions/all").json()[0]

        assert charge["location"]["street_name"] is None
        assert charge["location"]["label"] == me.location.description

    def test_the_cost_follows_the_tariff_and_ignores_a_meter_that_goes_backwards(self, user, me, make_card, make_transaction):
        # 20:50 and 20:55 Dutch time are normaal, 21:10 and 21:20 are dal. The drop from 4.0 to 3.5 costs nothing.
        evening = datetime(2026, 11, 2, 19, 50)
        make_transaction(make_card(me), [(0, 7.0, 2.0), (5, 7.0, 4.0), (20, 7.0, 3.5), (30, 7.0, 4.5)], started=evening)

        charge = user.get("/charge-transactions/all").json()[0]

        assert round(charge["total_cost"], 4) == round(2.0 * DEFAULT_PRICE + 2.0 * DEFAULT_PRICE + 1.0 * DAL_PRICE, 4)

    def test_a_charge_has_the_name_of_the_card_and_the_moment_of_its_last_measurement(
        self, user, me, make_card, make_transaction
    ):
        make_transaction(make_card(me, "04AABBCC", "Tesla"), [(0, 7.0, 1.0), (45, 7.0, 4.0)], started=datetime(2026, 11, 2, 10, 0))

        charge = user.get("/charge-transactions/all").json()[0]

        assert charge["card_name"] == "Tesla"
        assert charge["ended"] == "2026-11-02T10:45:00"

    def test_a_charge_without_measurements_has_no_end(self, user, me, make_card, make_transaction):
        make_transaction(make_card(me), logs=[])

        assert user.get("/charge-transactions/all").json()[0]["ended"] is None

    def test_a_charge_that_is_still_running_has_zero_energy(self, user, me, make_card, make_transaction):
        make_transaction(make_card(me), logs=[])

        charge = user.get("/charge-transactions/all").json()[0]

        assert (charge["final_energy_kwh"], charge["total_cost"]) == (0, 0)


class TestApiKeyEndpoints:
    def test_need_the_api_key(self, client):
        assert client.get("/charge-transactions/").status_code == 403
        assert client.get("/charge-transactions/resident/1").status_code == 403

    def test_all_transactions(self, client, api_key_headers, me, make_card, make_transaction):
        make_transaction(make_card(me), [(0, 7.0, 1.0)], final_energy_kwh=1.0)

        charges = client.get("/charge-transactions/", headers=api_key_headers).json()

        assert len(charges) == 1
        assert charges[0]["final_energy_kwh"] == 1.0
        assert len(charges[0]["power_logs"]) == 1

    def test_transactions_of_a_resident(self, client, api_key_headers, me, make_card, make_transaction, make_resident):
        other = make_resident(email="other@example.com")
        make_transaction(make_card(me, "04AABBCC"), [(0, 7.0, 1.0)])
        make_transaction(make_card(other, "04DDEEFF"), [(0, 7.0, 1.0)])

        charges = client.get(f"/charge-transactions/resident/{me.id}", headers=api_key_headers).json()

        assert [charge["rfid"] for charge in charges] == ["04AABBCC"]

    def test_resident_without_cards(self, client, api_key_headers, me):
        assert client.get(f"/charge-transactions/resident/{me.id}", headers=api_key_headers).json() == []

    def test_unknown_resident(self, client, api_key_headers):
        assert client.get("/charge-transactions/resident/9999", headers=api_key_headers).status_code == 404


class TestPowerLogsEndpoint:
    def test_needs_a_login(self, client):
        assert client.get("/power-logs/").status_code == 401

    def test_lists_the_newest_log_first(self, user, me, make_card, make_transaction):
        make_transaction(make_card(me), [(0, 5.0, 1.0), (5, 6.0, 2.0), (10, 7.0, 3.0)])

        logs = user.get("/power-logs/").json()

        assert [log["energy_kwh"] for log in logs] == [3.0, 2.0, 1.0]
        assert set(logs[0]) >= {"id", "charge_transaction_id", "created", "power_kw", "energy_kwh"}

    def test_skip_and_limit(self, user, me, make_card, make_transaction):
        make_transaction(make_card(me), [(0, 5.0, 1.0), (5, 6.0, 2.0), (10, 7.0, 3.0)])

        logs = user.get("/power-logs/", params={"skip": 1, "limit": 1}).json()

        assert [log["energy_kwh"] for log in logs] == [2.0]


class TestTheProfilesAChargeRanOn:
    def test_a_charge_lists_its_profiles_with_the_starting_profile_first(
        self, user, me, make_card, make_transaction, run_on_profiles
    ):
        charge = make_transaction(make_card(me), [(0, 7.0, 1.0)])
        run_on_profiles(charge, "standard", "boost", "standard")

        body = user.get("/charge-transactions/my-transactions").json()[0]

        assert [profile["name"] for profile in body["profiles"]] == ["standard", "boost", "standard"]
        assert body["starting_profile"] == "standard"
        assert set(body["profiles"][0]) == {"profile_id", "name", "started_at"}

    def test_the_starting_profile_is_the_first_one_even_when_the_resident_switched(
        self, user, me, make_card, make_transaction, run_on_profiles
    ):
        charge = make_transaction(make_card(me), [(0, 7.0, 1.0)])
        run_on_profiles(charge, "boost", "standard")

        body = user.get("/charge-transactions/my-transactions").json()[0]

        assert body["starting_profile"] == "boost"

    def test_a_charge_that_did_not_record_its_profile_has_none(self, user, me, make_card, make_transaction):
        make_transaction(make_card(me), [(0, 7.0, 1.0)])

        body = user.get("/charge-transactions/my-transactions").json()[0]

        assert body["profiles"] == []
        assert body["starting_profile"] is None

    def test_every_charge_has_its_own_profiles(self, user, me, make_card, make_transaction, run_on_profiles):
        card = make_card(me)
        first = make_transaction(card, [(0, 7.0, 1.0)])
        second = make_transaction(card, [(0, 7.0, 1.0)])
        run_on_profiles(first, "standard")
        run_on_profiles(second, "sunshine", "boost")

        charges = {charge["id"]: charge for charge in user.get("/charge-transactions/my-transactions").json()}

        assert [profile["name"] for profile in charges[first.id]["profiles"]] == ["standard"]
        assert [profile["name"] for profile in charges[second.id]["profiles"]] == ["sunshine", "boost"]

    def test_the_api_key_endpoints_show_them_too(
        self, client, api_key_headers, me, make_card, make_transaction, run_on_profiles
    ):
        charge = make_transaction(make_card(me), [(0, 7.0, 1.0)])
        run_on_profiles(charge, "boost")

        everything = client.get("/charge-transactions/", headers=api_key_headers).json()
        of_resident = client.get(f"/charge-transactions/resident/{me.id}", headers=api_key_headers).json()

        assert everything[0]["starting_profile"] == "boost"
        assert of_resident[0]["starting_profile"] == "boost"

    def test_the_profiles_go_with_the_charge_when_it_is_deleted(self, db, me, make_card, make_transaction, run_on_profiles):
        charge = make_transaction(make_card(me), [])
        run_on_profiles(charge, "standard")
        db.connection().exec_driver_sql("PRAGMA foreign_keys = ON")

        db.query(ChargeTransaction).filter(ChargeTransaction.id == charge.id).delete()
        db.commit()

        assert db.query(ChargeTransactionProfile).count() == 0

    def test_the_power_logs_show_the_starting_profile(
        self, user, me, make_card, make_transaction, run_on_profiles
    ):
        card = make_card(me)
        with_profile = make_transaction(card, [(0, 7.0, 1.0), (5, 7.0, 2.0)])
        without = make_transaction(card, [(0, 7.0, 5.0)])
        run_on_profiles(with_profile, "boost", "standard")

        logs = user.get("/power-logs/").json()

        by_energy = {log["energy_kwh"]: log["starting_profile"] for log in logs}
        assert by_energy == {1.0: "boost", 2.0: "boost", 5.0: None}
        assert without.id != with_profile.id


class TestCostCalculation:
    """crud.calculate_power_log_costs, the rule behind every price shown in the portals."""

    def logs(self, *readings, day=None):
        start = day or MONDAY_AFTERNOON
        return [
            PowerLog(id=index + 1, created=start + timedelta(minutes=5 * index), power_kw=7.0, energy_kwh=energy)
            for index, energy in enumerate(readings)
        ]

    def test_the_first_log_counts_in_full_then_only_the_increase(self, db):
        logs = calculate_power_log_costs(db, self.logs(2.0, 5.0, 5.5))

        assert [round(log.delta_power_cost, 4) for log in logs] == [0.60, 0.90, 0.15]

    def test_logs_are_ordered_by_time_before_the_increase_is_taken(self, db):
        shuffled = list(reversed(self.logs(2.0, 5.0)))

        calculate_power_log_costs(db, shuffled)

        by_energy = {log.energy_kwh: log.delta_power_cost for log in shuffled}
        assert round(by_energy[2.0], 4) == 0.60
        assert round(by_energy[5.0], 4) == 0.90

    def test_a_meter_that_goes_backwards_costs_nothing(self, db):
        logs = calculate_power_log_costs(db, self.logs(5.0, 4.0, 6.0))

        assert [round(log.delta_power_cost, 4) for log in logs] == [1.50, 0.0, 0.60]

    def test_no_logs(self, db):
        assert calculate_power_log_costs(db, []) == []

    def test_a_price_that_has_ended_does_not_apply_after_its_end_date(self, db, tariffs):
        tariffs.clear()
        tariffs.add(0.20, end_date=datetime(2026, 11, 10).date())

        before = calculate_power_log_costs(db, self.logs(1.0, day=datetime(2026, 11, 5, 12, 0)))
        after = calculate_power_log_costs(db, self.logs(1.0, day=datetime(2026, 11, 20, 12, 0)))

        assert (before[0].kwh_rate, round(before[0].delta_power_cost, 4)) == (0.20, 0.20)
        assert (after[0].kwh_rate, after[0].delta_power_cost) == (0.0, 0.0)

    def test_the_newest_price_applies_to_earlier_charges_too(self, db, tariffs):
        # Known limitation: prices have an end date but no start date, and the price without an end
        # date is also found for days before it was introduced. After a price change, old charges are
        # shown at the new price. Change this test together with the fix.
        tariffs.clear()
        tariffs.add(0.20, end_date=datetime(2026, 11, 10).date())
        tariffs.add(0.50, end_date=None, created=datetime(2026, 11, 10))

        old_charge = calculate_power_log_costs(db, self.logs(1.0, day=datetime(2026, 11, 5, 12, 0)))

        assert old_charge[0].kwh_rate == 0.50

    def test_no_price_known_means_no_cost(self, db, tariffs):
        tariffs.clear()

        logs = calculate_power_log_costs(db, self.logs(3.0))

        assert (logs[0].kwh_rate, logs[0].delta_power_cost) == (0.0, 0.0)
