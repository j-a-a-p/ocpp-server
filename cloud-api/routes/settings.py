"""The general settings, such as the petrol price. Everybody who is signed in can read them, only a manager changes them."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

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
    db: Session = Depends(get_db_dependency),
    _: Resident = Depends(require_manager),
):
    """Saves the general settings. Requires cookie-based authentication for management access."""
    settings = get_settings(db)
    settings.petrol_price_eur_liter = update.petrol_price_eur_liter
    settings.updated_at = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
    db.commit()
    db.refresh(settings)
    return settings
