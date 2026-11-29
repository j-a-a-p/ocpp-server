"""Migrations that change existing data, tested on data that was there before the migration."""
import re
import sqlite3

from conftest import MIGRATIONS, migration_files


def database_before(tmp_path, version: int) -> sqlite3.Connection:
    """A database migrated up to, but not including, the given version."""
    connection = sqlite3.connect(tmp_path / "old.db")
    for migration in migration_files():
        if int(re.match(r"V(\d+)__", migration.name).group(1)) < version:
            connection.executescript(migration.read_text())
    return connection


def add_session(connection: sqlite3.Connection, transaction_id: int, energies: list[float], stored_total: float | None):
    connection.execute(
        "INSERT INTO charge_transactions (id, station_id, rfid, final_energy_kwh) VALUES (?, 'CP1', 'A', ?)",
        (transaction_id, stored_total),
    )
    for minute, energy in enumerate(energies):
        connection.execute(
            "INSERT INTO power_logs (charge_transaction_id, created, power_kw, energy_kwh) VALUES (?, ?, 7, ?)",
            (transaction_id, f"2026-11-22 08:{minute:02d}:00", energy),
        )


def totals(connection: sqlite3.Connection) -> dict[int, float | None]:
    return dict(connection.execute("SELECT id, final_energy_kwh FROM charge_transactions").fetchall())


def test_v17_makes_every_existing_account_a_manager_and_a_resident(tmp_path):
    connection = database_before(tmp_path, 17)
    for number, status in enumerate(["ACTIVE", "INVITED"]):
        connection.execute(
            "INSERT INTO residents (full_name, email, status) VALUES (?, ?, ?)", (f"Person {number}", f"p{number}@example.com", status)
        )

    connection.executescript((MIGRATIONS / "V17__add_roles_and_address.sql").read_text())

    rows = connection.execute(
        "SELECT roles, street_name, house_number, house_number_suffix, household_head_id FROM residents"
    ).fetchall()
    assert rows == [("manager,resident", None, None, None, None)] * 2


def test_v17_gives_accounts_that_are_added_afterwards_no_roles(tmp_path):
    connection = database_before(tmp_path, 18)

    connection.execute("INSERT INTO residents (full_name, email, status) VALUES ('New', 'new@example.com', 'INVITED')")

    assert connection.execute("SELECT roles FROM residents").fetchall() == [("",)]


def test_v18_adds_an_empty_zip_code_and_city(tmp_path):
    connection = database_before(tmp_path, 18)
    connection.execute("INSERT INTO residents (full_name, email, status, roles) VALUES ('Anna', 'anna@example.com', 'ACTIVE', 'resident')")

    connection.executescript((MIGRATIONS / "V18__add_zip_code_and_city.sql").read_text())

    assert connection.execute("SELECT zip_code, city FROM residents").fetchall() == [(None, None)]


def test_v20_migrates_existing_residents_and_household_members_to_households(tmp_path):
    connection = database_before(tmp_path, 20)
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute(
        "INSERT INTO residents (id, full_name, email, status, roles, street_name, house_number, house_number_suffix, zip_code, city, household_head_id)"
        " VALUES (1, 'Anna', 'anna@example.com', 'ACTIVE', 'manager,resident', 'Hoofdstraat', '12', 'A', '3511 AB', 'Utrecht', NULL)"
    )
    connection.execute(
        "INSERT INTO residents (id, full_name, email, status, roles, street_name, house_number, house_number_suffix, zip_code, city, household_head_id)"
        " VALUES (2, 'Bob', 'bob@example.com', 'ACTIVE', 'resident', 'Hoofdstraat', '12', 'A', '3511 AB', 'Utrecht', 1)"
    )
    connection.execute(
        "INSERT INTO residents (id, full_name, email, status, roles)"
        " VALUES (3, 'Boss', 'boss@example.com', 'ACTIVE', 'manager')"
    )

    connection.executescript((MIGRATIONS / "V20__add_households.sql").read_text())

    households = connection.execute(
        "SELECT id, street_name, house_number, house_number_suffix, zip_code, city, start_date, end_date FROM households"
    ).fetchall()
    assert households == [(1, "Hoofdstraat", "12", "A", "3511 AB", "Utrecht", None, None)]

    residents = connection.execute(
        "SELECT id, household_id, is_main_member FROM residents ORDER BY id"
    ).fetchall()
    assert residents == [(1, 1, 1), (2, 1, 0), (3, None, 0)]

    # Partial unique index enforces at most one main member per household.
    import pytest
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute("UPDATE residents SET is_main_member = 1 WHERE id = 2")


def test_v21_gives_every_household_a_location(tmp_path):
    connection = database_before(tmp_path, 21)
    connection.execute("PRAGMA foreign_keys = ON")
    households = [
        (1, "Hoofdstraat", "12", "A", "3511 AB", "Utrecht"),
        (2, "hoofdstraat", "12", "a", None, None),  # the same place, spelled differently: an earlier residency
        (3, "Hoofdstraat", "12", None, "3511 AB", "Utrecht"),  # another suffix, another place
        (4, "Kerkstraat", "3", None, None, None),
        (5, None, None, None, None, None),  # never had an address
    ]
    for household in households:
        connection.execute(
            "INSERT INTO households (id, street_name, house_number, house_number_suffix, zip_code, city) VALUES (?, ?, ?, ?, ?, ?)",
            household,
        )

    connection.executescript((MIGRATIONS / "V21__add_locations.sql").read_text())

    locations = {
        row[0]: row[1:]
        for row in connection.execute(
            "SELECT id, street_name, house_number, house_number_suffix, zip_code, city, description FROM locations"
        )
    }
    by_household = dict(connection.execute("SELECT id, location_id FROM households"))
    assert len(locations) == 4
    assert by_household[1] == by_household[2]
    assert len({by_household[number] for number in (1, 3, 4, 5)}) == 4
    assert locations[by_household[1]][:3] == ("Hoofdstraat", "12", "A")
    assert locations[by_household[4]][:3] == ("Kerkstraat", "3", None)
    assert locations[by_household[5]] == (None, None, None, None, None, "Unknown location")

    # The address now lives on the location only: the legacy columns and their index are gone.
    columns = {row[1] for row in connection.execute("PRAGMA table_info(households)")}
    assert columns == {"id", "start_date", "end_date", "location_id"}
    assert connection.execute(
        "SELECT name FROM sqlite_master WHERE type = 'index' AND name = 'idx_households_address'"
    ).fetchall() == []


def test_v21_adds_no_unknown_location_when_every_household_has_an_address(tmp_path):
    connection = database_before(tmp_path, 21)
    connection.execute("INSERT INTO households (id, street_name, house_number) VALUES (1, 'Hoofdstraat', '12')")

    connection.executescript((MIGRATIONS / "V21__add_locations.sql").read_text())

    assert connection.execute("SELECT street_name, description FROM locations").fetchall() == [("Hoofdstraat", None)]


def test_a_location_needs_an_address_or_a_description_and_is_unique(tmp_path):
    import pytest

    connection = database_before(tmp_path, 22)

    with pytest.raises(sqlite3.IntegrityError):
        connection.execute("INSERT INTO locations (zip_code, city) VALUES ('3511 AB', 'Utrecht')")

    connection.execute("INSERT INTO locations (street_name, house_number) VALUES ('Hoofdstraat', '12')")
    connection.execute("INSERT INTO locations (street_name, house_number, description) VALUES ('Hoofdstraat', '12', 'Unit A')")
    connection.execute("INSERT INTO locations (description) VALUES ('Unit A')")
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute("INSERT INTO locations (street_name, house_number) VALUES ('HOOFDSTRAAT', '12')")
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute("INSERT INTO locations (description) VALUES ('unit a')")


def test_v11_counts_the_steps_upwards_and_ignores_drops(tmp_path):
    connection = database_before(tmp_path, 11)
    add_session(connection, 1, [1.0, 2.5, 4.0, 0.5, 1.5], stored_total=1.5)  # counter restarted after a pause
    add_session(connection, 2, [10.0, 12.0, 2.2], stored_total=2.2)  # last reading from another counter
    add_session(connection, 3, [1.0, 2.0, 3.0], stored_total=3.0)  # nothing wrong with this one

    connection.executescript((MIGRATIONS / "V11__recalculate_final_energy.sql").read_text())

    assert totals(connection) == {1: 5.0, 2: 12.0, 3: 3.0}


def test_v11_leaves_sessions_without_power_logs_alone(tmp_path):
    connection = database_before(tmp_path, 11)
    add_session(connection, 1, [], stored_total=None)
    add_session(connection, 2, [], stored_total=0)

    connection.executescript((MIGRATIONS / "V11__recalculate_final_energy.sql").read_text())

    assert totals(connection) == {1: None, 2: 0}
