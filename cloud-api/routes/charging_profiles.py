"""The charging profiles. They are provided with the system (see the migrations), so nothing here creates, changes or
removes one. Management can read them, a resident chooses the profile of their own charges."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

import crud
from charging_schedule import summarize_periods, summarize_sunshine
from dependencies import get_db_dependency, require_manager, require_resident
from models import FACTORY_PROFILE_TYPES, ChargingProfile, ProfileStatus, ProfileType, Resident, Settings
from schemas import (
    ChargingProfilePeriodResponse, ChargingProfileResponse,
    MyChargingProfileChoice, MyChargingProfileResponse, MyChargingProfileUpdate,
)
from typing import List

router = APIRouter()

LOCATION_NEEDED = "Set the location in Settings first"
NOT_OFFERED = "Not offered to residents"


def location_is_set(db: Session) -> bool:
    settings = db.get(Settings, 1)
    return settings is not None and settings.latitude is not None and settings.longitude is not None


def unavailable_reason(profile: ChargingProfile, location_set: bool) -> str | None:
    """Why residents cannot choose the profile now, None when they can."""
    if profile.status != ProfileStatus.ACTIVE or profile.profile_type not in FACTORY_PROFILE_TYPES:
        return NOT_OFFERED
    if profile.profile_type == ProfileType.SUNSHINE and not location_set:
        return LOCATION_NEEDED
    return None


def summarize(profile: ChargingProfile) -> str:
    periods = [(period.start_minute, period.limit_kw) for period in profile.periods]
    if profile.profile_type == ProfileType.SUNSHINE:
        return summarize_sunshine(periods)
    return summarize_periods(periods)


def describe(profile: ChargingProfile, location_set: bool) -> ChargingProfileResponse:
    return ChargingProfileResponse(
        id=profile.id,
        name=profile.name,
        profile_type=profile.profile_type.value,
        status=profile.status.value,
        is_default=bool(profile.is_default),
        summary=summarize(profile),
        unavailable_reason=unavailable_reason(profile, location_set),
        periods=[ChargingProfilePeriodResponse.model_validate(period) for period in profile.periods],
    )


def selectable_profiles(db: Session) -> list[ChargingProfile]:
    """The profiles a resident can charge with right now, standard first. The sunshine profile needs a location."""
    location_set = location_is_set(db)
    return [
        profile for profile in crud.get_charging_profiles(db)
        if unavailable_reason(profile, location_set) is None
    ]


def selected_profile(resident: Resident, profiles: list[ChargingProfile]) -> ChargingProfile | None:
    """The profile the resident picked, or the default when they have not picked one (or it cannot be chosen now)."""
    chosen = next((profile for profile in profiles if profile.id == resident.charging_profile_id), None)
    if chosen is not None:
        return chosen
    default = next((profile for profile in profiles if profile.is_default), None)
    return default or (profiles[0] if profiles else None)


def my_charging_profile_response(resident: Resident, profiles: list[ChargingProfile]) -> MyChargingProfileResponse:
    selected = selected_profile(resident, profiles)
    if selected is None:
        raise HTTPException(status_code=404, detail="No charging profile is available")
    return MyChargingProfileResponse(
        selected_id=selected.id,
        profiles=[
            MyChargingProfileChoice(id=profile.id, name=profile.name, summary=summarize(profile))
            for profile in profiles
        ],
    )


@router.get("/mine", response_model=MyChargingProfileResponse)
def get_my_charging_profile(
    db: Session = Depends(get_db_dependency),
    resident: Resident = Depends(require_resident),
):
    """The charging profiles this resident can use, and the one that applies now."""
    return my_charging_profile_response(resident, selectable_profiles(db))


@router.put("/mine", response_model=MyChargingProfileResponse)
def choose_my_charging_profile(
    choice: MyChargingProfileUpdate,
    db: Session = Depends(get_db_dependency),
    resident: Resident = Depends(require_resident),
):
    """The resident picks the profile their charges use."""
    profiles = selectable_profiles(db)
    chosen = next((profile for profile in profiles if profile.id == choice.profile_id), None)
    if chosen is None:
        raise HTTPException(status_code=404, detail="Charging profile not found")
    resident.charging_profile_id = chosen.id
    db.commit()
    db.refresh(resident)
    return my_charging_profile_response(resident, profiles)


@router.get("/", response_model=List[ChargingProfileResponse])
def get_charging_profiles(
    db: Session = Depends(get_db_dependency),
    _: Resident = Depends(require_manager),
):
    """The charging profiles and what they do. Requires cookie-based authentication for management access."""
    location_set = location_is_set(db)
    return [describe(profile, location_set) for profile in crud.get_charging_profiles(db)]


@router.get("/{profile_id}", response_model=ChargingProfileResponse)
def get_charging_profile(
    profile_id: int,
    db: Session = Depends(get_db_dependency),
    _: Resident = Depends(require_manager),
):
    """One charging profile. Requires cookie-based authentication for management access."""
    profile = crud.get_charging_profile(db, profile_id=profile_id)
    if profile is None or profile.profile_type not in FACTORY_PROFILE_TYPES:
        raise HTTPException(status_code=404, detail="Charging profile not found")
    return describe(profile, location_is_set(db))
