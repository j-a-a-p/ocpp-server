"""Migrations that change existing data, tested on data that was there before the migration."""
import re
import sqlite3

import pytest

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


def test_v22_gives_the_price_strategy_its_defaults_and_refuses_unknown_strategies(tmp_path):
    import pytest

    connection = database_before(tmp_path, 22)
    connection.executescript((MIGRATIONS / "V22__add_day_ahead_prices.sql").read_text())

    assert connection.execute(
        "SELECT strategy, energy_target_kwh, deadline_time, vat_percent FROM price_strategy"
    ).fetchall() == [("fixed_tariff", 0, "07:00", 21)]
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute("UPDATE price_strategy SET strategy = 'cheapest'")
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute("INSERT INTO price_strategy (id) VALUES (2)")


def test_v23_turns_every_charging_cost_into_a_normaal_and_a_dal_price(tmp_path):
    connection = database_before(tmp_path, 23)
    connection.execute("DELETE FROM charging_costs")
    connection.executemany(
        "INSERT INTO charging_costs (kwh_price, kwh_price_dal, end_date, created) VALUES (?, ?, ?, ?)",
        [
            (0.20, None, "2026-03-31", "2026-01-01 00:00:00"),  # from before dal existed: the same all day
            (0.30, 0.29, None, "2026-04-01 00:00:00"),
        ],
    )

    connection.executescript((MIGRATIONS / "V23__add_prices.sql").read_text())

    assert connection.execute(
        "SELECT price_type, total_price_eur_kwh, end_date, created, energy_tax_eur_kwh, vat_percent "
        "FROM prices ORDER BY price_type, created"
    ).fetchall() == [
        ("dal", 0.29, None, "2026-04-01 00:00:00", 0, 21),
        ("normaal", 0.20, "2026-03-31", "2026-01-01 00:00:00", 0, 21),
        ("normaal", 0.30, None, "2026-04-01 00:00:00", 0, 21),
    ]


def test_v23_keeps_the_day_ahead_log_exactly_as_it_is(tmp_path):
    connection = database_before(tmp_path, 23)
    connection.executemany(
        "INSERT INTO day_ahead_prices (starts_at, price_eur_mwh, fetched_at) VALUES (?, ?, ?)",
        [("2026-11-29 12:00:00", 150.0, "2026-11-28 13:00:00"), ("2026-11-29 12:15:00", -20.0, "2026-11-28 13:00:00")],
    )

    connection.executescript((MIGRATIONS / "V23__add_prices.sql").read_text())

    assert connection.execute("SELECT starts_at, price_eur_mwh, fetched_at FROM day_ahead_prices ORDER BY starts_at").fetchall() == [
        ("2026-11-29 12:00:00", 150.0, "2026-11-28 13:00:00"),
        ("2026-11-29 12:15:00", -20.0, "2026-11-28 13:00:00"),
    ]
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute("INSERT INTO day_ahead_prices (starts_at, price_eur_mwh) VALUES ('2026-11-29 12:00:00', 1)")


def test_v23_turns_the_price_strategy_into_the_energy_price_without_grid_fee_and_fixed_cost(tmp_path):
    connection = database_before(tmp_path, 23)
    connection.execute(
        "UPDATE price_strategy SET strategy = 'day_ahead', markup_eur_kwh = 0.02, energy_tax_eur_kwh = 0.10,"
        " grid_fee_eur_kwh = 0.05, fixed_monthly_eur = 3.5, energy_target_kwh = 30, deadline_time = '06:30', vat_percent = 9"
    )

    connection.executescript((MIGRATIONS / "V23__add_prices.sql").read_text())

    assert connection.execute(
        "SELECT id, price_type, energy_target_kwh, deadline_time, markup_eur_kwh, energy_tax_eur_kwh, vat_percent FROM energy_price"
    ).fetchall() == [(1, "day_ahead_15min", 30, "06:30", 0.02, 0.10, 9)]
    columns = [row[1] for row in connection.execute("PRAGMA table_info(energy_price)")]
    assert "grid_fee_eur_kwh" not in columns
    assert "fixed_monthly_eur" not in columns


def test_v23_keeps_the_fixed_tariff_as_normaal_dal_and_drops_the_old_tables(tmp_path):
    connection = database_before(tmp_path, 23)

    connection.executescript((MIGRATIONS / "V23__add_prices.sql").read_text())

    assert connection.execute("SELECT price_type FROM energy_price").fetchall() == [("normaal_dal",)]
    tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert {"prices", "energy_price", "day_ahead_prices"} <= tables
    assert not tables & {"charging_costs", "price_strategy"}


def test_v23_prices_are_only_tariffs_with_a_known_type(tmp_path):
    connection = database_before(tmp_path, 23)
    connection.executescript((MIGRATIONS / "V23__add_prices.sql").read_text())
    insert = "INSERT INTO prices (price_type, total_price_eur_kwh) VALUES (?, 0.2)"

    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(insert, ("fixed", ))
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(insert, ("day_ahead_15min", ))
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute("INSERT INTO prices (price_type, total_price_eur_kwh) VALUES ('normaal', -0.1)")

    connection.execute(insert, ("normaal", ))
    connection.execute(insert, ("normaal", ))  # a tariff can be changed by a new row with its own end date


def test_v24_turns_the_energy_price_into_the_first_version_from_2000(tmp_path):
    connection = database_before(tmp_path, 24)
    connection.execute(
        "UPDATE energy_price SET price_type = 'day_ahead_15min', energy_target_kwh = 30, deadline_time = '06:30',"
        " markup_eur_kwh = 0.02, energy_tax_eur_kwh = 0.10, vat_percent = 9"
    )

    connection.executescript((MIGRATIONS / "V24__version_energy_price.sql").read_text())

    assert connection.execute(
        "SELECT valid_from, price_type, energy_target_kwh, deadline_time, markup_eur_kwh, energy_tax_eur_kwh, vat_percent "
        "FROM energy_price_versions"
    ).fetchall() == [("2000-01-01 00:00:00", "day_ahead_15min", 30, "06:30", 0.02, 0.10, 9)]
    tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert "energy_price" not in tables


def test_v24_keeps_one_version_per_start_and_only_known_price_types(tmp_path):
    connection = database_before(tmp_path, 24)
    connection.executescript((MIGRATIONS / "V24__version_energy_price.sql").read_text())

    connection.execute("INSERT INTO energy_price_versions (valid_from) VALUES ('2026-11-29 10:30:00')")
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute("INSERT INTO energy_price_versions (valid_from) VALUES ('2026-11-29 10:30:00')")
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute("INSERT INTO energy_price_versions (valid_from, price_type) VALUES ('2026-11-29 10:45:00', 'fixed')")


def test_v26_adds_the_settings_with_a_petrol_price_of_two_euro_per_liter(tmp_path):
    connection = database_before(tmp_path, 26)

    connection.executescript((MIGRATIONS / "V26__add_settings.sql").read_text())

    assert connection.execute("SELECT id, petrol_price_eur_liter FROM settings").fetchall() == [(1, 2.0)]


def test_v26_keeps_one_settings_row_with_a_positive_petrol_price(tmp_path):
    connection = database_before(tmp_path, 26)
    connection.executescript((MIGRATIONS / "V26__add_settings.sql").read_text())

    with pytest.raises(sqlite3.IntegrityError):
        connection.execute("INSERT INTO settings (id) VALUES (2)")
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute("UPDATE settings SET petrol_price_eur_liter = 0")

def test_v28_adds_both_pricing_strategies_enabled_and_refuses_unknown_ones(tmp_path):
    connection = database_before(tmp_path, 28)

    connection.executescript((MIGRATIONS / "V28__add_pricing_strategies.sql").read_text())

    assert connection.execute("SELECT code, enabled FROM pricing_strategies ORDER BY code").fetchall() == [
        ("day_ahead_15min", 1),
        ("normaal_dal", 1),
    ]
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute("INSERT INTO pricing_strategies (code) VALUES ('cheapest')")
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute("UPDATE pricing_strategies SET enabled = 2 WHERE code = 'normaal_dal'")


def schedule_after_v29(connection: sqlite3.Connection) -> list[tuple]:
    connection.executescript((MIGRATIONS / "V29__add_pricing_strategy_schedule.sql").read_text())
    return connection.execute("SELECT strategy, start_date FROM pricing_strategy_schedule ORDER BY start_date").fetchall()


def add_version(connection: sqlite3.Connection, valid_from: str, price_type: str):
    connection.execute("INSERT INTO energy_price_versions (valid_from, price_type) VALUES (?, ?)", (valid_from, price_type))


def test_v29_starts_the_schedule_with_normaal_and_dal_from_2000(tmp_path):
    connection = database_before(tmp_path, 29)

    assert schedule_after_v29(connection) == [("normaal_dal", "2000-01-01")]


def test_v29_starts_with_day_ahead_when_that_was_the_strategy_from_the_start(tmp_path):
    connection = database_before(tmp_path, 29)
    connection.execute("UPDATE energy_price_versions SET price_type = 'day_ahead_15min'")

    assert schedule_after_v29(connection) == [("day_ahead_15min", "2000-01-01")]


def test_v29_makes_a_switch_of_every_change_of_the_price_type(tmp_path):
    connection = database_before(tmp_path, 29)
    add_version(connection, "2026-11-29 10:30:00", "day_ahead_15min")
    add_version(connection, "2026-12-03 09:00:00", "day_ahead_15min")  # same strategy: no switch
    add_version(connection, "2026-12-05 12:00:00", "normaal_dal")

    assert schedule_after_v29(connection) == [
        ("normaal_dal", "2000-01-01"),
        ("day_ahead_15min", "2026-11-29"),
        ("normaal_dal", "2026-12-05"),
    ]


def test_v29_keeps_the_price_type_column_and_changes_no_version(tmp_path):
    connection = database_before(tmp_path, 29)
    add_version(connection, "2026-11-29 10:30:00", "day_ahead_15min")

    schedule_after_v29(connection)

    assert connection.execute("SELECT valid_from, price_type FROM energy_price_versions ORDER BY valid_from").fetchall() == [
        ("2000-01-01 00:00:00", "normaal_dal"),
        ("2026-11-29 10:30:00", "day_ahead_15min"),
    ]


def test_v29_dates_a_late_evening_version_on_the_dutch_day(tmp_path):
    connection = database_before(tmp_path, 29)
    add_version(connection, "2026-11-29 23:30:00", "day_ahead_15min")  # 00:30 on the 30th in the Netherlands

    assert schedule_after_v29(connection)[-1] == ("day_ahead_15min", "2026-11-30")


def test_v29_gives_a_day_one_switch_when_the_price_type_changed_twice_that_day(tmp_path):
    connection = database_before(tmp_path, 29)
    add_version(connection, "2026-11-29 08:00:00", "day_ahead_15min")
    add_version(connection, "2026-11-29 09:00:00", "normaal_dal")
    add_version(connection, "2026-11-29 10:00:00", "day_ahead_15min")

    # One switch per day: the last one of that day wins.
    assert schedule_after_v29(connection) == [("normaal_dal", "2000-01-01"), ("day_ahead_15min", "2026-11-29")]


def test_v29_without_any_version_the_tariffs_apply(tmp_path):
    connection = database_before(tmp_path, 29)
    connection.execute("DELETE FROM energy_price_versions")

    assert schedule_after_v29(connection) == [("normaal_dal", "2000-01-01")]


def test_the_schedule_has_one_switch_per_day_and_only_known_strategies(tmp_path):
    connection = database_before(tmp_path, 29)
    schedule_after_v29(connection)

    connection.execute("INSERT INTO pricing_strategy_schedule (strategy, start_date) VALUES ('day_ahead_15min', '2026-12-10')")
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute("INSERT INTO pricing_strategy_schedule (strategy, start_date) VALUES ('normaal_dal', '2026-12-10')")
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute("INSERT INTO pricing_strategy_schedule (strategy, start_date) VALUES ('cheapest', '2026-12-11')")
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute("INSERT INTO pricing_strategy_schedule (strategy, start_date) VALUES ('normaal_dal', NULL)")
