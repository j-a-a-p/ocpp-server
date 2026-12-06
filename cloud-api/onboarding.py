"""The trial of a card that a resident added from the portal: it has to be used for a charge within 10 minutes,
otherwise it is offboarded (deleted) and has to be added again."""
import asyncio
import logging
from datetime import datetime, timedelta

from sqlalchemy import exists
from sqlalchemy.orm import Session

from database import SessionLocal
from models import Card, ChargeTransaction

logger = logging.getLogger(__name__)

ONBOARDING_WINDOW = timedelta(minutes=10)
CLEANUP_INTERVAL_SECONDS = 15


def utc_now() -> datetime:
    return datetime.utcnow().replace(microsecond=0)


def offboard_expired_cards(db: Session, now: datetime | None = None) -> list[str]:
    """Ends the trial of every card on trial. A card that has been used for a charge is a normal card from then on.
    A card whose time is up without a charge is deleted. Returns the numbers of the deleted cards."""
    now = now or utc_now()
    used = exists().where(ChargeTransaction.rfid == Card.rfid)

    db.query(Card).filter(Card.onboarding_expires_at.is_not(None), used).update(
        {Card.onboarding_expires_at: None}, synchronize_session=False
    )
    expired = db.query(Card).filter(Card.onboarding_expires_at.is_not(None), Card.onboarding_expires_at <= now, ~used).all()
    offboarded = [card.rfid for card in expired]
    for card in expired:
        db.delete(card)
    db.commit()
    if offboarded:
        logger.info("Offboarded cards that were not used within %s: %s", ONBOARDING_WINDOW, ", ".join(offboarded))
    return offboarded


def _cleanup() -> None:
    db = SessionLocal()
    try:
        offboard_expired_cards(db)
    finally:
        db.close()


async def run_offboarding() -> None:
    """Runs for as long as the cloud API runs. Errors are logged; the next run comes as planned."""
    while True:
        try:
            await asyncio.to_thread(_cleanup)
        except Exception:
            logger.exception("Offboarding of unused cards failed")
        await asyncio.sleep(CLEANUP_INTERVAL_SECONDS)
