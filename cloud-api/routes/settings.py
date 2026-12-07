"""The general settings, such as the petrol price and the location. Everybody who is signed in can read them, only a manager changes them."""
from datetime import datetime, timezone

from fastapi import APIRouter, BackgroundTasks, Depends
from sqlalchemy.orm import Session

import sunshine
from dependencies import get_authenticated_active_resident, get_db_dependency, require_manager
from models import Resident, Settings
from schemas import SettingsResponse, SettingsUpdate

router = APIRouter(prefix="/settings", tags=["settings"])


def get_settings(db: Session) -> Settings:
    """The settings row. Created with the defaults when it is missing."""
    settings = db.get(Settings, 1)
    if settings is None:
        settings = Settings(id=1)
        db.add(settings)
        db.commit()
        db.refresh(settings)
    return settings


@router.get("/", response_model=SettingsResponse)
def read_settings(db: Session = Depends(get_db_dependency), _: Resident = Depends(get_authenticated_active_resident)):
    """The general settings. Requires cookie-based authentication."""
    return get_settings(db)


@router.put("/", response_model=SettingsResponse)
def update_settings(
    update: SettingsUpdate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db_dependency),
    _: Resident = Depends(require_manager),
):
    """Saves the general settings. Only the fields in the request change. Requires cookie-based authentication for
    management access.

    A new location empties the sunshine of the old location and fetches the sunshine of the new one right away."""
    settings = get_settings(db)
    sent = update.model_fields_set
    location_changed = False

    if "petrol_price_eur_liter" in sent:
        settings.petrol_price_eur_liter = update.petrol_price_eur_liter
    if "latitude" in sent or "longitude" in sent:
        location_changed = (settings.latitude, settings.longitude) != (update.latitude, update.longitude)
        settings.latitude = update.latitude
        settings.longitude = update.longitude

    settings.updated_at = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
    db.commit()
    db.refresh(settings)

    if location_changed:
        sunshine.clear_sunshine(db)
        if settings.latitude is not None:
            background_tasks.add_task(sunshine.retrieve_in_background)
    return settings
