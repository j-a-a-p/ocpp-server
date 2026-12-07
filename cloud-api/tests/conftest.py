"""Fixtures for the cloud API tests.

Every test gets its own SQLite database, built from the real Flyway migrations, and
a fake mailbox instead of AWS SES. The real FastAPI app runs on top, so the tests
cover routing, authentication, the database schema and the business rules together.
"""
import os
import re
import sqlite3
import subprocess
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest import mock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

# main.py runs `flyway migrate` when it is imported. The tests build their own databases.
# The daily retrieval of the day-ahead prices and of the sunshine must not reach the internet from the tests.
os.environ["DAY_AHEAD_RETRIEVAL"] = "0"
os.environ["SUNSHINE_RETRIEVAL"] = "0"
with mock.patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0, "", "")):
    from main import app

import constants
import dependencies
import invite
from models import (
    Card, ChargeTransaction, ChargeTransactionProfile, ChargingProfile, Household, Location, PowerLog, Price,
    PricingStrategySchedule, RefusedCard, Resident, ResidentStatus, parse_roles,
)
from tariff import local_today

MIGRATIONS = Path(__file__).resolve().parents[1] / "db" / "migrations"
API_KEY = "test-api-key-for-the-machine-endpoints"
INVITE_URL = "https://charge.example.test/resident-ui"
JWT_SECRET = "test-secret-with-enough-length-for-hs256"


def migration_files() -> list[Path]:
    return sorted(MIGRATIONS.glob("V*.sql"), key=lambda path: int(re.match(r"V(\d+)__", path.name).group(1)))


@pytest.fixture
def session_factory(tmp_path):
    """A migrated, empty database, with foreign keys enforced like in production."""
    path = tmp_path / "cloud.db"
    raw = sqlite3.connect(path)
    for migration in migration_files():
        raw.executescript(migration.read_text())
    raw.commit()
    raw.close()

    engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def enforce_foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")

    factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    def get_test_db():
        session = factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[dependencies.get_db_dependency] = get_test_db
    yield factory
    app.dependency_overrides.clear()
    engine.dispose()


@pytest.fixture
def db(session_factory):
    """A session to arrange and check data directly in the database."""
    session = session_factory()
    yield session
    session.close()


@pytest.fixture
def outbox(monkeypatch):
    """The mails that would have gone out through SES."""
    sent = []

    class FakeSender:
        def send_email(self, sender, recipient, subject, body, html_body=None):
            sent.append({"sender": sender, "recipient": recipient, "subject": subject, "body": body, "html": html_body})

    monkeypatch.setattr(invite, "SESEmailSender", FakeSender)
    monkeypatch.setattr(invite, "INVITE_URL", INVITE_URL)
    monkeypatch.setattr(invite, "JWT_SECRET", JWT_SECRET)
    return sent


@pytest.fixture
def client(session_factory, outbox):
    """A visitor who is not logged in."""
    return TestClient(app)


@pytest.fixture(autouse=True)
def configured_api_key(monkeypatch):
    """The key that the configuration file of the server would hold."""
    monkeypatch.setattr(constants, "API_KEY", API_KEY)


@pytest.fixture
def api_key_headers():
    return {"X-API-Key": API_KEY}


@pytest.fixture
def sunshine_fetches(session_factory, monkeypatch):
    """Open-Meteo is never reached: the forecast is a fake, and the retrieval uses the test database.

    The list holds the (latitude, longitude) of every forecast that was asked for. Every forecast is two hours:
    900 W/m², then no sun."""
    import sunshine

    monkeypatch.setattr(sunshine, "SessionLocal", session_factory)
    asked = []

    def fake_fetch(latitude, longitude):
        asked.append((latitude, longitude))
        return [(datetime(2026, 6, 15, 10), 900.0), (datetime(2026, 6, 15, 11), 0.0)]

    monkeypatch.setattr(sunshine, "fetch_sunshine", fake_fetch)
    return asked


@pytest.fixture
def make_location(db):
    """A location with an address, a description or both. The same place twice gives the same location."""

    def make(street_name=None, house_number=None, house_number_suffix=None, zip_code=None, city=None, description=None) -> Location:
        identity = Location.identity_of(street_name, house_number, house_number_suffix, description)
        for location in db.query(Location).all():
            if location.identity == identity:
                return location
        if street_name is None and description is None:
            description = f"Unit {db.query(Location).count() + 1}"
        location = Location(
            street_name=street_name, house_number=house_number, house_number_suffix=house_number_suffix,
            zip_code=zip_code, city=city, description=description,
        )
        db.add(location)
        db.commit()
        return location

    return make


@pytest.fixture
def make_resident(db, make_location):
    def make(
        email="resident@example.com",
        full_name="Test Resident",
        status=ResidentStatus.ACTIVE,
        roles="manager,resident",
        street_name=None,
        house_number=None,
        house_number_suffix=None,
        zip_code=None,
        city=None,
        description=None,
        location=None,
        location_id=None,
        residency_start_date=None,
        residency_end_date=None,
        household_id=None,
        household_head_id=None,
        is_main_member=None,
        **extra,
    ) -> Resident:
        """By default a manager who is also a resident, like every account that existed before roles. A household
        is at the given location, or at the place given by the address and description, or at a location of its own."""

        def location_id_of_new_household() -> int:
            if location_id is not None:
                return location_id
            return (location or make_location(
                street_name=street_name, house_number=house_number, house_number_suffix=house_number_suffix,
                zip_code=zip_code, city=city, description=description,
            )).id

        if household_id is None and household_head_id is not None:
            head = db.get(Resident, household_head_id)
            if head and head.household_id is not None:
                household_id = head.household_id
            else:
                household = Household(
                    location_id=location_id_of_new_household(),
                    start_date=residency_start_date,
                    end_date=residency_end_date,
                )
                db.add(household)
                db.flush()
                household_id = household.id
            if is_main_member is None:
                is_main_member = False
        elif household_id is None and "resident" in parse_roles(roles):
            household = Household(
                location_id=location_id_of_new_household(),
                start_date=residency_start_date,
                end_date=residency_end_date,
            )
            db.add(household)
            db.flush()
            household_id = household.id
            if is_main_member is None:
                is_main_member = True

        resident = Resident(
            email=email,
            full_name=full_name,
            status=status,
            roles=roles,
            household_id=household_id,
            is_main_member=bool(is_main_member),
            **extra,
        )
        db.add(resident)
        db.commit()
        db.refresh(resident)
        return resident

    return make


@pytest.fixture
def make_card(db):
    def make(resident: Resident, rfid="04AABBCC", name=None) -> Card:
        card = Card(rfid=rfid, name=name or f"Card {rfid}", resident_id=resident.id)
        db.add(card)
        db.commit()
        return card

    return make


@pytest.fixture
def run_on_profiles(db):
    """Notes the profiles that a charge ran on, by name, in order: the first is the starting profile."""

    def run(transaction: ChargeTransaction, *names: str, started: datetime | None = None) -> None:
        started = started or datetime.utcnow().replace(microsecond=0)
        for index, name in enumerate(names):
            profile = db.query(ChargingProfile).filter(ChargingProfile.name == name).one()
            db.add(ChargeTransactionProfile(
                charge_transaction_id=transaction.id, charging_profile_id=profile.id,
                started_at=started + timedelta(minutes=10 * index),
            ))
        db.commit()
        db.refresh(transaction)

    return run


@pytest.fixture
def make_transaction(db):
    """A charge with power logs. `logs` are (minutes after the start, kW, kWh on the meter)."""

    def make(card: Card, logs=(), station_id="CP1", started: datetime | None = None, final_energy_kwh=None) -> ChargeTransaction:
        started = started or datetime.utcnow().replace(microsecond=0)
        transaction = ChargeTransaction(
            station_id=station_id, rfid=card.rfid, created=started,
            final_energy_kwh=final_energy_kwh if final_energy_kwh is not None else (logs[-1][2] if logs else None),
        )
        db.add(transaction)
        db.commit()
        for minutes, power_kw, energy_kwh in logs:
            db.add(PowerLog(
                charge_transaction_id=transaction.id,
                created=started + timedelta(minutes=minutes),
                power_kw=power_kw, energy_kwh=energy_kwh,
            ))
        db.commit()
        db.refresh(transaction)
        return transaction

    return make


@pytest.fixture
def tariffs(db):
    """The normaal and dal prices in the database. The migrations start with 0.30 normaal and 0.29 dal."""

    class Tariffs:
        @staticmethod
        def clear():
            db.query(Price).filter(Price.price_type.in_(["normaal", "dal"])).delete(synchronize_session=False)
            db.commit()

        @staticmethod
        def add(normaal, dal=None, end_date=None, created=datetime(2026, 1, 1), energy_tax=0.0, vat_percent=21.0):
            """A version of the prices: a normaal price and, unless dal is None, a dal price."""
            for price_type, total in (("normaal", normaal), ("dal", dal)):
                if total is not None:
                    db.add(Price(
                        price_type=price_type, total_price_eur_kwh=total, end_date=end_date, created=created,
                        energy_tax_eur_kwh=energy_tax, vat_percent=vat_percent,
                    ))
            db.commit()

    return Tariffs


@pytest.fixture
def use_strategy(db):
    """Puts a pricing strategy in force from a day on, by default from yesterday. The migrations start with the
    normaal and dal strategy from 2000-01-01."""

    def use(strategy: str, start: date | None = None) -> PricingStrategySchedule:
        row = PricingStrategySchedule(strategy=strategy, start_date=start or local_today() - timedelta(days=1))
        db.add(row)
        db.commit()
        return row

    return use


@pytest.fixture
def make_refused_card(db):
    def make(rfid="DEADBEEF", station_id="CP1", age=timedelta(0)) -> RefusedCard:
        refused = RefusedCard(rfid=rfid, station_id=station_id, created=datetime.utcnow() - age)
        db.add(refused)
        db.commit()
        db.refresh(refused)
        return refused

    return make


@pytest.fixture
def login_as(session_factory, outbox):
    """A client with the cookie of the given resident, like after following a login link."""

    def login(resident: Resident) -> TestClient:
        database = session_factory()
        try:
            _session, token = invite.create_auth_session(database, resident.id, None)
        finally:
            database.close()
        browser = TestClient(app)
        browser.cookies.set("auth_token", token)
        return browser

    return login


@pytest.fixture
def me(make_resident):
    """The resident who is logged in in the `user` client."""
    return make_resident(email="me@example.com", full_name="Me Myself")


@pytest.fixture
def user(login_as, me):
    return login_as(me)
