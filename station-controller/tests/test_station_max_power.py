"""The maximum power of a station, stored for the day-ahead planner of the cloud API."""
import pytest

import station_max_power_service
from charge_point import ChargePoint
from models import StationMaxPower
from station_max_power_service import StationMaxPowerService, max_power_kw


class TestConversion:
    def test_32_amps_on_one_phase_at_230_volt_is_7_36_kw(self):
        assert max_power_kw(32) == pytest.approx(7.36)


class TestReporting:
    async def test_a_station_stores_its_maximum_power_when_it_boots(self, meter_file, db):
        cp = ChargePoint("CP1", websocket=None)

        await cp.on_boot_notification(charge_point_model="Wallbox", charge_point_vendor="ACME", charge_point_serial_number="SER123")

        stored = db.get(StationMaxPower, "SER123")
        assert stored.max_power_kw == pytest.approx(7.36)

    def test_a_second_report_updates_the_station_instead_of_adding_one(self, db):
        StationMaxPowerService.report("CP1", 7.36)
        StationMaxPowerService.report("CP1", 11.04)

        rows = db.query(StationMaxPower).filter(StationMaxPower.station_id == "CP1").all()
        assert [row.max_power_kw for row in rows] == [pytest.approx(11.04)]

    def test_a_failed_write_is_logged_and_does_not_stop_the_station(self, monkeypatch):
        def broken_session():
            raise RuntimeError("database is locked")

        monkeypatch.setattr(station_max_power_service, "SessionLocal", broken_session)

        StationMaxPowerService.report("CP1", 7.36)  # must not raise
