"""Which pricing strategies can be used. Manager only: management switches a strategy on or off."""
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from crud import energy_price_versions, pricing_strategies
from dependencies import get_db_dependency, require_manager
from models import PricingStrategy, Resident
from schemas import PricingStrategyResponse, PricingStrategyUpdate

router = APIRouter(prefix="/pricing-strategies", tags=["pricing-strategies"])


def strategy_response(row: PricingStrategy, in_use: str) -> PricingStrategyResponse:
    return PricingStrategyResponse(code=row.code, enabled=row.enabled, in_use=row.code == in_use, updated_at=row.updated_at)


@router.get("/", response_model=list[PricingStrategyResponse])
def read_pricing_strategies(db: Session = Depends(get_db_dependency), _: Resident = Depends(require_manager)):
    """Every pricing strategy, whether management allows it and whether it is the one in use."""
    in_use = energy_price_versions(db)[0].price_type
    return [strategy_response(row, in_use) for row in pricing_strategies(db)]


@router.put("/{code}", response_model=PricingStrategyResponse)
def update_pricing_strategy(
    code: Literal["normaal_dal", "day_ahead_15min"],
    update: PricingStrategyUpdate,
    db: Session = Depends(get_db_dependency),
    _: Resident = Depends(require_manager),
):
    """Switches a strategy on or off. The strategy in use cannot be switched off: switch the energy price to another
    strategy first, so charging always has a strategy that is allowed."""
    in_use = energy_price_versions(db)[0].price_type
    if not update.enabled and code == in_use:
        raise HTTPException(
            status_code=409,
            detail="This pricing strategy is in use. Switch the energy price to another strategy first.",
        )
    row = next(row for row in pricing_strategies(db) if row.code == code)
    if row.enabled != update.enabled:
        row.enabled = update.enabled
        row.updated_at = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
        db.commit()
        db.refresh(row)
    return strategy_response(row, in_use)
