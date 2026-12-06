from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from crud import find_location, get_location, get_locations
from dependencies import get_db_dependency, require_manager
from models import Location, Resident, ResidentStatus
from schemas import LocationCreate, LocationResponse, LocationUpdate
from tariff import local_today

router = APIRouter(prefix="/locations", tags=["locations"])

DUPLICATE = "This location already exists"


def _invitation_of(member: Resident | None, now: datetime) -> str:
    """Where the main member stands: active, invited (the invitation can still be used), expired or not invited."""
    if member is None:
        return "not_invited"
    if member.status == ResidentStatus.ACTIVE:
        return "active"
    if member.invite_expires_at is not None and member.invite_expires_at >= now:
        return "invited"
    return "expired"


def _response(location: Location, today: date, now: datetime) -> LocationResponse:
    current = next((household for household in location.households if household.state_on(today) == "active"), None)
    # The household that lives there, else the one that moves in next. Households that ended do not count: the
    # location has nobody to invite then.
    upcoming = sorted(
        (household for household in location.households if household.state_on(today) == "upcoming"),
        key=lambda household: household.start_date,
    )
    expected = current or (upcoming[0] if upcoming else None)
    main_member = expected.main_member if expected else None
    return LocationResponse(
        id=location.id,
        street_name=location.street_name,
        house_number=location.house_number,
        house_number_suffix=location.house_number_suffix,
        zip_code=location.zip_code,
        city=location.city,
        description=location.description,
        label=location.label,
        household_count=len(location.households),
        current_household_id=current.id if current else None,
        invitation=_invitation_of(main_member, now),
        main_member_id=main_member.id if main_member else None,
        main_member_name=main_member.full_name if main_member else None,
        main_member_email=main_member.email if main_member else None,
    )


@router.get("/", response_model=list[LocationResponse])
def read_locations(
    db: Session = Depends(get_db_dependency),
    _: Resident = Depends(require_manager),
):
    """All locations, by street, house number and description, with the number of households, the household that
    lives there today and the invitation of its main member (the household that moves in next when nobody lives
    there yet). Requires the manager role."""
    today, now = local_today(), datetime.utcnow()
    return [_response(location, today, now) for location in get_locations(db)]


@router.post("/", response_model=LocationResponse, status_code=201)
def create_location(
    fields: LocationCreate,
    db: Session = Depends(get_db_dependency),
    _: Resident = Depends(require_manager),
):
    """Add a location: an address, a description, or both. Requires the manager role."""
    if find_location(db, fields):
        raise HTTPException(status_code=409, detail=DUPLICATE)
    location = Location(**fields.model_dump())
    db.add(location)
    db.commit()
    db.refresh(location)
    return _response(location, local_today(), datetime.utcnow())


@router.put("/{location_id}", response_model=LocationResponse)
def update_location(
    location_id: int,
    fields: LocationUpdate,
    db: Session = Depends(get_db_dependency),
    _: Resident = Depends(require_manager),
):
    """Change a location. The households there stay connected to it. Requires the manager role."""
    location = get_location(db, location_id)
    if not location:
        raise HTTPException(status_code=404, detail="Location not found")
    if find_location(db, fields, exclude_location_id=location.id):
        raise HTTPException(status_code=409, detail=DUPLICATE)
    for name, value in fields.model_dump().items():
        setattr(location, name, value)
    db.commit()
    db.refresh(location)
    return _response(location, local_today(), datetime.utcnow())


@router.delete("/{location_id}", status_code=204)
def delete_location(
    location_id: int,
    db: Session = Depends(get_db_dependency),
    _: Resident = Depends(require_manager),
):
    """Remove a location that no household was ever connected to. Requires the manager role."""
    location = get_location(db, location_id)
    if not location:
        raise HTTPException(status_code=404, detail="Location not found")
    if location.households:
        raise HTTPException(status_code=409, detail="This location has households, so it cannot be removed")
    db.delete(location)
    db.commit()
