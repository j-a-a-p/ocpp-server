from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from crud import find_location, get_location, get_locations
from dependencies import get_db_dependency, require_manager
from models import Location, Resident
from schemas import LocationCreate, LocationResponse, LocationUpdate
from tariff import local_today

router = APIRouter(prefix="/locations", tags=["locations"])

DUPLICATE = "This location already exists"


def _response(location: Location, today: date) -> LocationResponse:
    current = next((household for household in location.households if household.state_on(today) == "active"), None)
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
    )


@router.get("/", response_model=list[LocationResponse])
def read_locations(
    db: Session = Depends(get_db_dependency),
    _: Resident = Depends(require_manager),
):
    """All locations, by street, house number and description, with the number of households and the household that
    lives there today. Requires the manager role."""
    today = local_today()
    return [_response(location, today) for location in get_locations(db)]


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
    return _response(location, local_today())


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
    return _response(location, local_today())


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
