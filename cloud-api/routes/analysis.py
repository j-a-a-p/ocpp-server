"""The month by month analysis of the charged energy: the cost per pricing strategy (manager) and the usage (resident)."""
from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from analysis import strategy_costs, usage_per_month
from crud import strategy_in_use
from day_ahead import first_charge_day
from dependencies import get_authenticated_active_resident, get_db_dependency, require_manager
from models import Card, DayAheadPrice, Resident
from schemas import StrategyCostsResponse, UsageResponse
from tariff import to_local

router = APIRouter(prefix="/analysis", tags=["analysis"])


@router.get("/strategy-costs", response_model=StrategyCostsResponse)
def read_strategy_costs(db: Session = Depends(get_db_dependency), _: Resident = Depends(require_manager)):
    """For every month of the past twelve months: the energy, and what it costs with the normaal and dal tariffs, with the
    day-ahead market price, and what the charge reports show. All from the real measurements. Manager only.

    The strategy in force today is `current_strategy`. `day_ahead_coverage` tells how much of a month's energy has a
    stored market price; the rest is priced with the tariff."""
    first_price, last_price = db.query(func.min(DayAheadPrice.starts_at), func.max(DayAheadPrice.starts_at)).one()
    return {
        **strategy_costs(db),
        "charges_from": first_charge_day(db),
        "day_ahead_prices_from": to_local(first_price).date() if first_price else None,
        "day_ahead_prices_until": to_local(last_price).date() if last_price else None,
    }


@router.get("/usage", response_model=UsageResponse)
def read_usage(db: Session = Depends(get_db_dependency), resident: Resident = Depends(get_authenticated_active_resident)):
    """For every month of the past twelve months: the energy charged at the chargers by everybody together, and the
    energy and cost of the charges with the signed-in resident's own cards, as billed and by each pricing strategy.
    Only totals of the others are given."""
    rfids = {card.rfid for card in db.query(Card).filter(Card.resident_id == resident.id)}
    return {"current_strategy": strategy_in_use(db), "months": usage_per_month(db, rfids)}
