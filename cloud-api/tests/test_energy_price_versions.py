"""The energy price settings are versioned: a change adds a version that applies from the current 15 minute period,
and each day-ahead period is priced with the version that applied when it started."""
from datetime import datetime

from crud import energy_price_at, energy_price_versions
from models import EnergyPriceVersion
from routes.day_ahead import quarter_hour_start

SETTINGS = {
    "price_type": "normaal_dal",
    "energy_target_kwh": 0,
    "deadline_time": "07:00",
    "markup_eur_kwh": 0,
    "energy_tax_eur_kwh": 0,
    "vat_percent": 21,
}


def json_body(**changes):
    """The settings as the API takes them, with the given changes."""
    return {**SETTINGS, **changes}


def versions_in_db(db) -> list[EnergyPriceVersion]:
    db.expire_all()
    return db.query(EnergyPriceVersion).order_by(EnergyPriceVersion.valid_from).all()


class TestSaving:
    def test_the_migrated_settings_are_the_first_version_from_2000(self, db):
        versions = versions_in_db(db)

        assert [version.valid_from for version in versions] == [datetime(2000, 1, 1)]

    def test_a_change_adds_a_version_that_applies_from_the_current_period(self, user, db):
        user.put("/energy-price", json=json_body(energy_tax_eur_kwh=0.10))

        versions = versions_in_db(db)
        assert len(versions) == 2
        assert versions[-1].valid_from == quarter_hour_start(versions[-1].valid_from)
        assert versions[-1].energy_tax_eur_kwh == 0.10
        assert versions[0].energy_tax_eur_kwh == 0

    def test_saving_the_same_settings_adds_no_version(self, user, db):
        user.put("/energy-price", json=json_body(energy_tax_eur_kwh=0.10))

        user.put("/energy-price", json=json_body(energy_tax_eur_kwh=0.10))

        assert len(versions_in_db(db)) == 2

    def test_saving_twice_within_one_period_keeps_one_version_with_the_last_values(self, user, db):
        user.put("/energy-price", json=json_body(energy_tax_eur_kwh=0.10))
        user.put("/energy-price", json=json_body(energy_tax_eur_kwh=0.12))

        versions = versions_in_db(db)
        assert len(versions) == 2
        assert versions[-1].energy_tax_eur_kwh == 0.12

    def test_the_settings_read_are_the_newest_version(self, user):
        user.put("/energy-price", json=json_body(markup_eur_kwh=0.02))

        assert user.get("/energy-price").json()["markup_eur_kwh"] == 0.02


class TestWhichVersionApplies:
    def versions(self, *starts):
        return [EnergyPriceVersion(valid_from=start, markup_eur_kwh=index) for index, start in enumerate(starts)]

    def test_a_moment_gets_the_newest_version_that_had_started_by_then(self):
        newest_first = list(reversed(self.versions(datetime(2000, 1, 1), datetime(2026, 11, 29, 10, 30))))

        assert energy_price_at(newest_first, datetime(2026, 11, 29, 10, 30)).markup_eur_kwh == 1
        assert energy_price_at(newest_first, datetime(2026, 11, 29, 10, 29, 59)).markup_eur_kwh == 0
        assert energy_price_at(newest_first, datetime(2030, 1, 1)).markup_eur_kwh == 1

    def test_a_moment_before_the_first_version_gets_the_first_version(self):
        newest_first = list(reversed(self.versions(datetime(2026, 11, 1), datetime(2026, 11, 29, 10, 30))))

        assert energy_price_at(newest_first, datetime(2020, 1, 1)).markup_eur_kwh == 0

    def test_a_period_before_a_change_keeps_the_settings_it_had(self, db):
        db.add(EnergyPriceVersion(valid_from=datetime(2026, 11, 29, 10, 30), markup_eur_kwh=0.05))
        db.commit()

        versions = energy_price_versions(db)

        assert energy_price_at(versions, datetime(2026, 11, 29, 10, 15)).markup_eur_kwh == 0
        assert energy_price_at(versions, datetime(2026, 11, 29, 10, 30)).markup_eur_kwh == 0.05

    def test_a_period_from_before_a_change_gets_the_energy_tax_of_its_own_time(self, user, db):
        # An earlier version from 2026: a period of that time keeps its energy tax, the saved one applies later on.
        db.add(EnergyPriceVersion(valid_from=datetime(2026, 1, 1), energy_tax_eur_kwh=0.10))
        db.commit()
        user.put("/energy-price", json=json_body(energy_tax_eur_kwh=0.20))

        versions = energy_price_versions(db)

        assert energy_price_at(versions, datetime(2026, 6, 1, 10, 15)).energy_tax_eur_kwh == 0.10
        assert energy_price_at(versions, datetime(2999, 1, 1)).energy_tax_eur_kwh == 0.20
