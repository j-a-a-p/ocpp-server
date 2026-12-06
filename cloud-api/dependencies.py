from datetime import datetime, timedelta

from sqlalchemy.orm import Session, selectinload
from database import get_db
from fastapi import Depends, HTTPException, Cookie, Request, Response
from invite import create_auth_session, set_auth_cookie, verify_auth_token
from models import AuthSession, Household, Resident, ResidentStatus, Role

get_db_dependency = get_db

# A request rewrites last_used_at at most this often, so the list stays roughly current.
SESSION_TOUCH_AFTER = timedelta(minutes=5)


def get_authenticated_active_resident(
    request: Request,
    response: Response,
    db: Session = Depends(get_db_dependency),
    auth_token: str = Cookie(None),
) -> Resident:
    """The signed-in resident. The cookie must belong to a session that has not been signed out.

    A cookie from before sessions existed has no session id. The first request with it creates a
    session (keeping the old expiry) and replaces the cookie, so that device stays signed in.
    The session is on `request.state.auth_session` so the device list can mark this device.
    """
    if not auth_token:
        raise HTTPException(status_code=401, detail="Missing auth token")

    verified = verify_auth_token(auth_token)
    if not verified:
        raise HTTPException(status_code=401, detail="Invalid auth token")

    resident = (
        db.query(Resident)
        .options(selectinload(Resident.household).selectinload(Household.members))
        .filter(Resident.id == verified.resident_id)
        .first()
    )
    if not resident:
        raise HTTPException(status_code=404, detail="Resident not found")

    if resident.status != ResidentStatus.ACTIVE:
        raise HTTPException(status_code=401, detail="Account is not active")

    if verified.jti:
        session = db.query(AuthSession).filter(AuthSession.token_id == verified.jti).first()
        if session is None or session.resident_id != resident.id or session.expires_at <= datetime.utcnow():
            raise HTTPException(status_code=401, detail="Invalid auth token")
        if datetime.utcnow() - session.last_used_at >= SESSION_TOUCH_AFTER:
            session.last_used_at = datetime.utcnow().replace(microsecond=0)
            db.commit()
            db.refresh(session)
    else:
        session, token = create_auth_session(db, resident.id, request.headers.get("user-agent"), verified.expires_at)
        set_auth_cookie(response, request, token, session.expires_at)

    request.state.auth_session = session
    return resident


def require_role(role: Role):
    """Dependency factory: the logged in account must have this role, otherwise 403."""
    def dependency(resident: Resident = Depends(get_authenticated_active_resident)) -> Resident:
        if not resident.has_role(role):
            raise HTTPException(status_code=403, detail=f"This requires the {role.value} role")
        return resident

    return dependency


require_manager = require_role(Role.MANAGER)
require_resident = require_role(Role.RESIDENT)
