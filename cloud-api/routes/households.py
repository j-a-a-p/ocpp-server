from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy.orm import Session
from datetime import datetime
from schemas import (
    HouseholdMemberCreate, HouseholdMemberResponse, HouseholdResponse, HouseholdSummaryResponse,
    HouseholdTerminationUpdate, HouseholdUpdate, LocationInfo, ResidentResponse,
)
from crud import get_household, get_location, get_resident, check_household_date_conflict
from household_overview import all_households, household_summary, is_charging, last_charges
from dependencies import get_db_dependency, require_manager
from models import Resident, Role
from routes.residents import invite_account
from tariff import local_today

router = APIRouter(prefix="/households", tags=["households"])


def _household_response(household, last_charge, today, now) -> HouseholdResponse:
    members = sorted(household.members, key=lambda member: (not member.is_main_member, member.full_name.casefold()))
    return HouseholdResponse(
        id=household.id,
        location_id=household.location_id,
        location=LocationInfo.model_validate(household.location),
        start_date=household.start_date,
        end_date=household.end_date,
        state=household.state_on(today),
        members=[
            HouseholdMemberResponse(
                id=member.id, full_name=member.full_name, email=member.email,
                status=member.status.value, is_main_member=member.is_main_member,
            )
            for member in members
        ],
        last_charged_at=last_charge,
        charging=is_charging(last_charge, now),
    )


# The fixed paths come before /{household_id}.

@router.get("/", response_model=list[HouseholdResponse])
def read_households(
    db: Session = Depends(get_db_dependency),
    _: Resident = Depends(require_manager),
):
    """All households with their members and when they last charged, ordered by location. Requires the manager role."""
    today, now = local_today(), datetime.utcnow()
    last = last_charges(db)
    return [_household_response(household, last.get(household.id), today, now) for household in all_households(db)]


@router.get("/summary", response_model=HouseholdSummaryResponse)
def read_household_summary(
    db: Session = Depends(get_db_dependency),
    _: Resident = Depends(require_manager),
):
    """How many households there are, how many charged in the last 30 days, and the residencies that start or end
    within 30 days before or after today. Requires the manager role."""
    return household_summary(db, local_today(), datetime.utcnow())


@router.put("/{household_id}", response_model=HouseholdResponse)
def update_household(
    household_id: int,
    update: HouseholdUpdate,
    db: Session = Depends(get_db_dependency),
    _: Resident = Depends(require_manager),
):
    """Move a household to another location and change its residency start and end date. The residencies at one
    location must not overlap. Requires the manager role."""
    household = get_household(db, household_id)
    if not household:
        raise HTTPException(status_code=404, detail="Household not found")
    if not get_location(db, update.location_id):
        raise HTTPException(status_code=404, detail="Location not found")

    conflict = check_household_date_conflict(
        db, update.location_id, update.start_date, update.end_date, exclude_household_id=household.id,
    )
    if conflict:
        status_code = 400 if "cannot be before" in conflict else 409
        raise HTTPException(status_code=status_code, detail=conflict)

    household.location_id = update.location_id
    household.start_date = update.start_date
    household.end_date = update.end_date
    db.commit()

    household = get_household(db, household_id)
    return _household_response(household, last_charges(db).get(household.id), local_today(), datetime.utcnow())


@router.post("/{household_id}/members", response_model=ResidentResponse)
def add_household_member(
    household_id: int,
    member: HouseholdMemberCreate,
    db: Session = Depends(get_db_dependency),
    _: Resident = Depends(require_manager),
):
    """Invite a new household member into an active or upcoming household. Requires the manager role."""
    household = get_household(db, household_id)
    if not household:
        raise HTTPException(status_code=404, detail="Household not found")
    if household.state_on(local_today()) == "ended":
        raise HTTPException(status_code=400, detail="Cannot add a household member to a residency that has already ended")

    return invite_account(
        db, member.email, member.full_name, [Role.RESIDENT],
        household_id=household.id, is_main_member=False,
    )


@router.put("/{household_id}/termination", response_model=list[ResidentResponse])
def set_household_termination(
    household_id: int,
    update: HouseholdTerminationUpdate,
    db: Session = Depends(get_db_dependency),
    _: Resident = Depends(require_manager),
):
    """Set, change or clear (null) the residency end date of a household and all its members. Requires the manager role."""
    household = get_household(db, household_id)
    if not household:
        raise HTTPException(status_code=404, detail="Household not found")

    conflict = check_household_date_conflict(
        db, household.location_id, household.start_date, update.end_date, exclude_household_id=household.id,
    )
    if conflict:
        status_code = 400 if "cannot be before" in conflict else 409
        raise HTTPException(status_code=status_code, detail=conflict)

    household.end_date = update.end_date
    db.commit()

    refreshed = get_household(db, household_id)
    return [get_resident(db, member.id) for member in refreshed.members]
