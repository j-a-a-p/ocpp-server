from dataclasses import dataclass
from datetime import datetime, timedelta
import secrets
from constants import JWT_SECRET, INVITE_URL, INVITE_EXPIRATION_DAYS, JWT_EXPIRATION_DAYS
import jwt
from typing import Iterable, Optional
from fastapi import Request, Response
from sqlalchemy.orm import Session
from ses_mail_sender import SESEmailSender
from email_templates import render_action_email
from models import AuthSession
from security import request_is_https
import logging

# Set up logging
logger = logging.getLogger(__name__)

def generate_invitation_token() -> tuple[str, datetime]:
    """Generate a secure token and expiration date."""
    token = secrets.token_urlsafe(32)
    expires_at = datetime.utcnow() + timedelta(days=INVITE_EXPIRATION_DAYS)
    return token, expires_at

@dataclass(frozen=True)
class VerifiedAuthToken:
    resident_id: int
    jti: Optional[str]
    expires_at: datetime


def generate_auth_token(resident_id: int, token_id: str, expires_at: Optional[datetime] = None) -> str:
    """A JWT for one device session. `token_id` is the `jti` and matches `auth_sessions.token_id`."""
    exp = expires_at or (datetime.utcnow() + timedelta(days=JWT_EXPIRATION_DAYS))
    return jwt.encode(
        {"resident_id": resident_id, "jti": token_id, "exp": exp},
        JWT_SECRET,
        algorithm="HS256",
    )


def verify_auth_token(token: str) -> Optional[VerifiedAuthToken]:
    """The resident, the session id and the expiry of a valid JWT. None when it is missing, bad or expired.

    A token from before sessions existed has no `jti`. It is still valid until it expires; the caller
    turns it into a session on first use.
    """
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=["HS256"])
    except jwt.PyJWTError:
        return None
    resident_id = payload.get("resident_id")
    exp = payload.get("exp")
    if not isinstance(resident_id, int) or not isinstance(exp, int):
        return None
    jti = payload.get("jti")
    if jti is not None and not isinstance(jti, str):
        return None
    return VerifiedAuthToken(resident_id=resident_id, jti=jti, expires_at=datetime.utcfromtimestamp(exp))


# Checked in this order: Edge and Chrome both mention Chrome and Safari in the User-Agent.
_BROWSERS = (
    ("Edg/", "Edge"),
    ("EdgiOS", "Edge"),
    ("OPR/", "Opera"),
    ("Opera", "Opera"),
    ("Chrome/", "Chrome"),
    ("CriOS", "Chrome"),
    ("Firefox/", "Firefox"),
    ("FxiOS", "Firefox"),
    ("Safari/", "Safari"),
)


def describe_device(user_agent: Optional[str]) -> str:
    """A short name for the device list, such as "Chrome on Windows". No extra dependency."""
    if not user_agent or not user_agent.strip():
        return "Unknown device"
    browser = next((name for needle, name in _BROWSERS if needle in user_agent), None)
    if "iPhone" in user_agent:
        os_name = "iPhone"
    elif "iPad" in user_agent:
        os_name = "iPad"
    elif "Android" in user_agent:
        os_name = "Android"
    elif "Windows" in user_agent:
        os_name = "Windows"
    elif "Mac OS X" in user_agent or "Macintosh" in user_agent:
        os_name = "macOS"
    elif "Linux" in user_agent:
        os_name = "Linux"
    else:
        os_name = None
    if browser and os_name:
        return f"{browser} on {os_name}"
    return browser or os_name or "Unknown device"


def create_auth_session(
    db: Session, resident_id: int, user_agent: Optional[str], expires_at: Optional[datetime] = None,
) -> tuple[AuthSession, str]:
    """A new device session and the cookie value for it. `expires_at` keeps the lifetime of an old cookie."""
    expires_at = (expires_at or datetime.utcnow() + timedelta(days=JWT_EXPIRATION_DAYS)).replace(microsecond=0)
    now = datetime.utcnow().replace(microsecond=0)
    session = AuthSession(
        resident_id=resident_id,
        token_id=secrets.token_urlsafe(32),
        device_name=describe_device(user_agent),
        created=now,
        last_used_at=now,
        expires_at=expires_at,
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return session, generate_auth_token(resident_id, session.token_id, expires_at)


def set_auth_cookie(response: Response, request: Request, token: str, expires_at: datetime, *, secure: Optional[bool] = None) -> None:
    """The auth cookie. It lasts until the session expires, so a kept-alive old login is not extended."""
    remaining = int((expires_at - datetime.utcnow()).total_seconds())
    response.set_cookie(
        key="auth_token",
        value=token,
        httponly=True,
        secure=request_is_https(request) if secure is None else secure,
        samesite="lax",
        max_age=max(remaining, 0),
    )


def clear_auth_cookie(response: Response, request: Request) -> None:
    response.delete_cookie(
        key="auth_token",
        httponly=True,
        secure=request_is_https(request),
        samesite="lax",
    )
    
# What each role gets in the invitation: the portal to use and what it is for. A new role needs an entry here.
ROLE_PORTALS = {
    "resident": {
        "name": "Resident portal",
        "path": "resident-ui",
        "purpose": "see your charging sessions, what you pay per kWh and manage your charging cards",
    },
    "manager": {
        "name": "Management portal",
        "path": "management-ui",
        "purpose": "manage residents, stations and charging prices, and see all charges",
    },
}


def _site_url() -> str:
    """The address of the site, without the portal: INVITE_URL points at the resident portal."""
    base_url = INVITE_URL.rstrip('/')
    if base_url.endswith('/resident-ui'):
        base_url = base_url[:-len('/resident-ui')]
    return base_url


def _invited_portals(roles: Iterable) -> list[dict]:
    """The portals of the roles, in a fixed order. Accounts without a known role are treated as residents."""
    names = {str(getattr(role, "value", role)) for role in roles}
    portals = [portal for role, portal in ROLE_PORTALS.items() if role in names]
    return portals or [ROLE_PORTALS["resident"]]


def invitation_content(roles: Iterable) -> dict:
    """The subject, the portal in the header, the text and the portal links of an invitation for these roles."""
    portals = _invited_portals(roles)
    site_url = _site_url()
    links = [(portal["name"], f"{site_url}/{portal['path']}/") for portal in portals]

    if len(portals) == 1:
        portal = portals[0]
        subject = f"You are invited to the Charger {portal['name'].lower()}"
        header = portal["name"]
        paragraphs = [f"You have been invited to the {portal['name'].lower()}. There you can {portal['purpose']}."]
    else:
        subject = "You are invited to Charger"
        header = " and ".join(portal["name"] for portal in portals)
        paragraphs = [
            "You have been invited to Charger with more than one role.",
            *[f"In the {portal['name'].lower()} you can {portal['purpose']}." for portal in portals],
        ]
    paragraphs.append("Activate your account to get started.")
    return {"subject": subject, "portal": header, "paragraphs": paragraphs, "portal_links": links}


def send_invitation_email(email: str, token: str, roles: Iterable = ("resident",)):
    """Send the invitation email. The text and the links follow the roles of the account."""
    try:
        sender = SESEmailSender()
        # The account is activated in the resident portal, whatever the roles are.
        activation_link = f"{INVITE_URL.rstrip('/')}/activate?token={token}"

        content = invitation_content(roles)
        subject = content["subject"]
        body, html_body = render_action_email(
            portal=content["portal"],
            heading="Welcome to Charger",
            paragraphs=content["paragraphs"],
            button_label="Activate my account",
            link=activation_link,
            note=f"This invitation expires in {INVITE_EXPIRATION_DAYS} days.",
            portal_links=content["portal_links"],
        )

        logger.info(f"Sending invitation email to {email}")
        sender.send_email(
            sender="charger@aircokopen.nu",
            recipient=email,
            subject=subject,
            body=body,
            html_body=html_body,
        )
        logger.info(f"Invitation email sent successfully to {email}")

    except Exception as e:
        logger.error(f"Failed to send invitation email to {email}: {str(e)}")
        raise Exception(f"Failed to send invitation email: {str(e)}")

def send_login_email(email: str, token: str, flow: str = "resident"):
    """Send login email to the resident."""
    try:
        sender = SESEmailSender()

        base_url = _site_url()

        # Generate different login links based on flow
        if flow == "management":
            portal = "Management portal"
            login_link = f"{base_url}/management-ui/login?token={token}"
            subject = "Login to Management Portal"
            intro = "Use the button below to sign in to the management portal."
        else:
            portal = "Resident portal"
            login_link = f"{base_url}/resident-ui/login?token={token}"
            subject = "Login to Resident Portal"
            intro = "Use the button below to sign in to the resident portal."

        body, html_body = render_action_email(
            portal=portal,
            heading="Your sign-in link",
            paragraphs=[intro, "There is no password: the link signs you in once."],
            button_label="Sign in",
            link=login_link,
            note="This link expires in 1 hour and works only once.",
        )

        logger.info(f"Sending login email to {email} for {flow} flow")
        sender.send_email(
            sender="charger@aircokopen.nu",
            recipient=email,
            subject=subject,
            body=body,
            html_body=html_body,
        )
        logger.info(f"Login email sent successfully to {email}")

    except Exception as e:
        logger.error(f"Failed to send login email to {email}: {str(e)}")
        raise Exception(f"Failed to send login email: {str(e)}")
