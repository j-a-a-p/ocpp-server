"""Which pricing strategies can be used, and from which day each one is in use. Manager only."""
from datetime import date, datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session

from crud import (
    drop_redundant_switches, pricing_strategies, pricing_strategy_enabled, pricing_strategy_schedule, strategy_on,
)
from dependencies import get_db_dependency, require_manager
from models import PricingStrategy, PricingStrategySchedule, Resident
from schemas import (
    PricingStrategyResponse, PricingStrategyScheduleCreate, PricingStrategyScheduleResponse, PricingStrategyUpdate,
)
from tariff import local_today

router = APIRouter(prefix="/pricing-strategies", tags=["pricing-strategies"])


def strategy_response(row: PricingStrategy, in_use: str, scheduled: dict[str, date]) -> PricingStrategyResponse:
    return PricingStrategyResponse(
        code=row.code,
        enabled=row.enabled,
        in_use=row.code == in_use,
        scheduled_from=scheduled.get(row.code),
        updated_at=row.updated_at,
    )


def next_scheduled_starts(schedule: list[PricingStrategySchedule], today: date) -> dict[str, date]:
    """For each strategy with a switch after today, the day of the first one."""
    starts: dict[str, date] = {}
    for row in sorted(schedule, key=lambda row: row.start_date):
        if row.start_date > today:
            starts.setdefault(row.strategy, row.start_date)
    return starts


def schedule_response(row: PricingStrategySchedule, in_force: PricingStrategySchedule, today: date) -> PricingStrategyScheduleResponse:
    if row.start_date > today:
        status = "scheduled"
    elif row is in_force:
        status = "current"
    else:
        status = "past"
    return PricingStrategyScheduleResponse(id=row.id, strategy=row.strategy, start_date=row.start_date, status=status, created=row.created)


def in_force_row(schedule: list[PricingStrategySchedule], today: date) -> PricingStrategySchedule:
    """The switch that is in force on a day: the latest one that started on or before it (the schedule is latest first)."""
    return next((row for row in schedule if row.start_date <= today), schedule[-1])


@router.get("/", response_model=list[PricingStrategyResponse])
def read_pricing_strategies(db: Session = Depends(get_db_dependency), _: Resident = Depends(require_manager)):
    """Every pricing strategy: whether management allows it, whether it is in force today and from which day a
    scheduled switch to it starts."""
    schedule = pricing_strategy_schedule(db)
    today = local_today()
    in_use = strategy_on(schedule, today)
    scheduled = next_scheduled_starts(schedule, today)
    return [strategy_response(row, in_use, scheduled) for row in pricing_strategies(db)]


@router.put("/{code}", response_model=PricingStrategyResponse)
def update_pricing_strategy(
    code: Literal["normaal_dal", "day_ahead_15min"],
    update: PricingStrategyUpdate,
    db: Session = Depends(get_db_dependency),
    _: Resident = Depends(require_manager),
):
    """Switches a strategy on or off. The strategy in force today, and a strategy that a switch is scheduled to, cannot
    be switched off: switch to another strategy first (or cancel the scheduled switch), so there is always a
    strategy that is allowed."""
    schedule = pricing_strategy_schedule(db)
    today = local_today()
    in_use = strategy_on(schedule, today)
    scheduled = next_scheduled_starts(schedule, today)
    if not update.enabled and (code == in_use or code in scheduled):
        raise HTTPException(
            status_code=409,
            detail="This pricing strategy is in use or scheduled. Switch to another strategy first, or cancel the scheduled switch.",
        )
    row = next(row for row in pricing_strategies(db) if row.code == code)
    if row.enabled != update.enabled:
        row.enabled = update.enabled
        row.updated_at = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
        db.commit()
        db.refresh(row)
    return strategy_response(row, in_use, scheduled)


@router.get("/schedule", response_model=list[PricingStrategyScheduleResponse])
def read_schedule(db: Session = Depends(get_db_dependency), _: Resident = Depends(require_manager)):
    """The switches between pricing strategies, the latest start day first: the scheduled ones, the one in force today
    and the earlier ones."""
    schedule = pricing_strategy_schedule(db)
    today = local_today()
    in_force = in_force_row(schedule, today)
    return [schedule_response(row, in_force, today) for row in schedule]


@router.post("/schedule", response_model=PricingStrategyScheduleResponse, status_code=201)
def schedule_switch(
    switch: PricingStrategyScheduleCreate,
    db: Session = Depends(get_db_dependency),
    _: Resident = Depends(require_manager),
):
    """Switches to a strategy from a day on. The day (Dutch date) is tomorrow or later, so the energy that was
    charged already is not priced again. A switch on a day that already has one replaces it.

    Answers 409 when the strategy is switched off, or when it is the strategy in force the day before that day: then
    there is nothing to switch."""
    today = local_today()
    if switch.start_date <= today:
        raise HTTPException(status_code=400, detail="The strategy can only be switched from tomorrow on.")
    if not pricing_strategy_enabled(db, switch.strategy):
        raise HTTPException(status_code=409, detail="This pricing strategy is switched off by management.")

    schedule = pricing_strategy_schedule(db)
    others = [row for row in schedule if row.start_date != switch.start_date]
    if strategy_on(others, switch.start_date - timedelta(days=1)) == switch.strategy:
        raise HTTPException(status_code=409, detail="This pricing strategy is already in use the day before that day.")

    row = next((row for row in schedule if row.start_date == switch.start_date), None)
    if row is None:
        row = PricingStrategySchedule(start_date=switch.start_date, strategy=switch.strategy)
        db.add(row)
    else:
        row.strategy = switch.strategy
    db.commit()
    drop_redundant_switches(db, today)
    db.refresh(row)
    return schedule_response(row, in_force_row(pricing_strategy_schedule(db), today), today)


@router.delete("/schedule/{switch_id}", status_code=204)
def cancel_switch(
    switch_id: int,
    db: Session = Depends(get_db_dependency),
    _: Resident = Depends(require_manager),
):
    """Cancels a scheduled switch. A switch that has started already cannot be cancelled: energy was priced with it."""
    today = local_today()
    row = db.get(PricingStrategySchedule, switch_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Switch not found")
    if row.start_date <= today:
        raise HTTPException(status_code=409, detail="This switch has started already and cannot be cancelled.")
    db.delete(row)
    db.commit()
    drop_redundant_switches(db, today)
    return Response(status_code=204)
