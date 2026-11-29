from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy.orm import Session
from schemas import PriceResponse, ActiveChargingCostResponse, ChargingCostCreate
from crud import get_tariff_prices, get_active_tariff_prices, create_tariff_prices
from dependencies import get_db_dependency, get_authenticated_active_resident, require_manager
from models import Resident
from pricing import net_price_eur_kwh
from tariff import DAL, NORMAAL, tariff_at
from datetime import datetime, timezone
import logging

# Set up logging
logger = logging.getLogger(__name__)

router = APIRouter(prefix="/charging-costs", tags=["charging-costs"])

@router.get("/", response_model=list[PriceResponse])
def read_charging_costs(
    skip: int = 0, 
    limit: int = 100, 
    db: Session = Depends(get_db_dependency),
    _: Resident = Depends(require_manager)
):
    """The normaal and dal prices, newest first, each with its energy tax, VAT and calculated net price.
    Requires cookie-based authentication for management access."""
    return get_tariff_prices(db, skip=skip, limit=limit)

@router.get("/active", response_model=ActiveChargingCostResponse)
def read_active_charging_cost(
    db: Session = Depends(get_db_dependency),
    _: Resident = Depends(get_authenticated_active_resident)
):
    """Get the prices in force now, with the tariff and price that apply right now.
    Requires cookie-based authentication."""
    active = get_active_tariff_prices(db)
    normaal = active.get(NORMAAL)
    if not normaal:
        raise HTTPException(status_code=404, detail="No active charging cost found")
    dal = active.get(DAL, normaal)  # without a separate dal price, dal costs the same as normaal
    now = datetime.now(timezone.utc)
    tariff = tariff_at(now)
    return ActiveChargingCostResponse(
        id=normaal.id,
        kwh_price=normaal.total_price_eur_kwh,
        kwh_price_dal=dal.total_price_eur_kwh,
        end_date=normaal.end_date,
        created=normaal.created,
        current_tariff=tariff,
        current_kwh_price=(normaal if tariff == NORMAAL else dal).total_price_eur_kwh,
        normaal=PriceResponse.model_validate(normaal),
        dal=PriceResponse.model_validate(dal),
    )

@router.post("/", response_model=list[PriceResponse])
def create_new_charging_cost(
    charging_cost: ChargingCostCreate, 
    db: Session = Depends(get_db_dependency),
    _: Resident = Depends(require_manager)
):
    """Create a new normaal and dal price, starting on a date. The prices include energy tax and VAT.
    Requires cookie-based authentication for management access."""
    try:
        logger.info(f"Received charging cost data: kwh_price={charging_cost.kwh_price}, kwh_price_dal={charging_cost.kwh_price_dal}, start_date={charging_cost.start_date}")
        
        if charging_cost.kwh_price <= 0:
            raise HTTPException(status_code=400, detail="kWh price must be positive")
        if charging_cost.kwh_price_dal is not None and charging_cost.kwh_price_dal <= 0:
            raise HTTPException(status_code=400, detail="kWh price for dal must be positive")
        if charging_cost.energy_tax_eur_kwh < 0:
            raise HTTPException(status_code=400, detail="Energy tax cannot be negative")
        if not 0 <= charging_cost.vat_percent <= 100:
            raise HTTPException(status_code=400, detail="VAT must be between 0 and 100 percent")
        for total in (charging_cost.kwh_price, charging_cost.kwh_price_dal):
            if total is not None and net_price_eur_kwh(total, charging_cost.energy_tax_eur_kwh, charging_cost.vat_percent) < 0:
                raise HTTPException(status_code=400, detail="The energy tax and VAT are more than the price")

        existing_prices = get_tariff_prices(db, limit=100)  # Get more prices to find the last end_date
        # Find the last known end_date (not the most recent record)
        last_known_end_date = max((price.end_date for price in existing_prices if price.end_date), default=None)
        if last_known_end_date and charging_cost.start_date < last_known_end_date:
            raise HTTPException(
                status_code=400,
                detail=f"Start date cannot be earlier than the last known end date ({last_known_end_date.strftime('%Y-%m-%d')})"
            )

        new_prices = create_tariff_prices(
            db,
            charging_cost.kwh_price,
            charging_cost.start_date,
            charging_cost.kwh_price_dal,
            charging_cost.energy_tax_eur_kwh,
            charging_cost.vat_percent,
        )

        logger.info(f"New prices created: normaal and dal, starting {charging_cost.start_date}")
        return new_prices
        
    except HTTPException:
        # Re-raise HTTP exceptions
        raise
    except Exception as e:
        logger.error(f"Error creating charging cost: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")
