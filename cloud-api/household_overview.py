"""The household overview of the management portal: the list of households, the numbers and the changes around today.

A household is "charging" when one of its members charged in the last ACTIVITY_DAYS days. A charge that delivered
no energy (a failed start) does not count, like on the charge reports. A household change is the start or the end
of a residency within CHANGE_WINDOW_DAYS days before or after today.
"""
from datetime import date, datetime, timedelta
from typing import Optional

from sqlalchemy import func
from sqlalchemy.orm import Session, selectinload

from models import Card, ChargeTransaction, Household, Resident

ACTIVITY_DAYS = 30
CHANGE_WINDOW_DAYS = 30


def last_charges(db: Session) -> dict[int, datetime]:
    """The moment of the last charge that delivered energy, by household id. Households that never charged are left out."""
    rows = (
        db.query(Resident.household_id, func.max(ChargeTransaction.created))
        .join(Card, Card.resident_id == Resident.id)
        .join(ChargeTransaction, ChargeTransaction.rfid == Card.rfid)
        .filter(Resident.household_id.isnot(None), ChargeTransaction.final_energy_kwh > 0)
        .group_by(Resident.household_id)
        .all()
    )
    return {household_id: created for household_id, created in rows}


def is_charging(last_charge: Optional[datetime], now: datetime) -> bool:
    return last_charge is not None and last_charge.replace(tzinfo=None) >= now - timedelta(days=ACTIVITY_DAYS)


def all_households(db: Session) -> list[Household]:
    """Every household with its members, ordered by location and then the newest residency first."""
    households = db.query(Household).options(selectinload(Household.members), selectinload(Household.location)).all()
    return sorted(
        households,
        key=lambda household: (
            household.location.sort_key,
            -(household.start_date.toordinal() if household.start_date else 0),
        ),
    )


def household_changes(households: list[Household], today: date) -> list[dict]:
    """The residencies that start or end within CHANGE_WINDOW_DAYS of today, in date order."""
    first = today - timedelta(days=CHANGE_WINDOW_DAYS)
    last = today + timedelta(days=CHANGE_WINDOW_DAYS)
    changes = []
    for household in households:
        main = household.main_member
        for change, day in (("starts", household.start_date), ("ends", household.end_date)):
            if day is not None and first <= day <= last:
                changes.append({
                    "household_id": household.id,
                    "location": household.location.label,
                    "change": change,
                    "date": day,
                    "main_member_name": main.full_name if main else None,
                    "member_count": len(household.members),
                })
    return sorted(changes, key=lambda item: (item["date"], item["location"].casefold(), item["change"]))


def household_summary(db: Session, today: date, now: datetime) -> dict:
    households = all_households(db)
    states = [household.state_on(today) for household in households]
    last = last_charges(db)
    return {
        "active_households": states.count("active"),
        "upcoming_households": states.count("upcoming"),
        "ended_households": states.count("ended"),
        "charging_households": sum(1 for household in households if is_charging(last.get(household.id), now)),
        "activity_days": ACTIVITY_DAYS,
        "change_window_days": CHANGE_WINDOW_DAYS,
        "changes": household_changes(households, today),
    }
