from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy.orm import Session, joinedload
from typing import List
from dependencies import get_db_dependency, require_manager
from models import ChargeTransactionProfile, PowerLog, Resident
from power_log_analytics import calculate_analytics
from schemas import PowerLogAnalyticsResponse, PowerLogWithProfileResponse

router = APIRouter(prefix="/power-logs", tags=["power-logs"])


def _starting_profiles(db: Session, transaction_ids: set[int]) -> dict[int, str]:
    """The name of the profile each of these charges started on: the first profile recorded for it."""
    starting: dict[int, str] = {}
    if not transaction_ids:
        return starting
    rows = (
        db.query(ChargeTransactionProfile)
        .options(joinedload(ChargeTransactionProfile.profile))
        .filter(ChargeTransactionProfile.charge_transaction_id.in_(transaction_ids))
        .order_by(ChargeTransactionProfile.id)
        .all()
    )
    for row in rows:
        starting.setdefault(row.charge_transaction_id, row.name)
    return starting

@router.get("/", response_model=List[PowerLogWithProfileResponse])
def get_power_logs(
    skip: int = 0,
    limit: int = 1000,
    db: Session = Depends(get_db_dependency),
    _: Resident = Depends(require_manager)
):
    """
    Get PowerLog data with pagination. Each log has the profile its charge started on (`starting_profile`).
    Requires cookie-based authentication for management access.
    """
    try:
        power_logs = (
            db.query(PowerLog)
            .order_by(PowerLog.created.desc())
            .offset(skip)
            .limit(limit)
            .all()
        )

        starting_profiles = _starting_profiles(db, {log.charge_transaction_id for log in power_logs})
        return [
            PowerLogWithProfileResponse.model_validate(log).model_copy(
                update={"starting_profile": starting_profiles.get(log.charge_transaction_id)}
            )
            for log in power_logs
        ]
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error retrieving PowerLog data: {str(e)}")

@router.get("/analytics", response_model=PowerLogAnalyticsResponse)
def get_power_log_analytics(
    db: Session = Depends(get_db_dependency),
    _: Resident = Depends(require_manager)
):
    """
    The current year, the last twelve months and the energy per hour of the day of the last three years.
    Requires cookie-based authentication for management access.
    """
    return calculate_analytics(db)
