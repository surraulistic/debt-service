from datetime import UTC, date, time

from sqlalchemy.orm import Session

from app.errors import DebtNotFound, Unauthorized
from app.repositories.debts import (
    find_owned_debt,
    get_debt_totals,
    get_owner_today,
    insert_debt,
    list_debts,
)
from app.schemas.debts import (
    DebtCreate,
    DebtListQuery,
    DebtListResponse,
    DebtResponse,
    DebtSummaryResponse,
    Direction,
)
from db.models import Debt


def _require_owner_today(session: Session, user_id: int) -> date:
    today = get_owner_today(session, user_id)
    if today is None:
        raise Unauthorized
    return today


def debt_response(debt: Debt, today: date) -> DebtResponse:
    overdue_days = 0
    if debt.status == "active" and debt.due_date and debt.due_date < today:
        overdue_days = (today - debt.due_date).days

    return DebtResponse(
        id=debt.id,
        direction=debt.direction,
        counterparty_name=debt.counterparty_name,
        initial_amount=f"{debt.initial_amount:.2f}",
        remaining_amount=f"{debt.remaining_amount:.2f}",
        repaid_amount=f"{debt.initial_amount - debt.remaining_amount:.2f}",
        due_date=debt.due_date,
        comment=debt.comment,
        status="overdue" if overdue_days else debt.status,
        overdue_days=overdue_days,
        remind_enabled=debt.remind_enabled,
        remind_days_before=debt.remind_days_before,
        remind_time=debt.remind_time.isoformat(timespec="minutes") if debt.remind_time else None,
        created_at=debt.created_at.astimezone(UTC),
        updated_at=debt.updated_at.astimezone(UTC),
        closed_at=debt.closed_at.astimezone(UTC) if debt.closed_at else None,
    )


def create_debt(session: Session, user_id: int, request: DebtCreate) -> DebtResponse:
    with session.begin():
        today = _require_owner_today(session, user_id)

        debt = Debt(
            user_id=user_id,
            direction=request.direction,
            counterparty_name=request.counterparty_name,
            initial_amount=request.amount,
            remaining_amount=request.amount,
            due_date=request.due_date,
            comment=request.comment or None,
            remind_enabled=request.remind_enabled,
            remind_days_before=request.remind_days_before,
            remind_time=time.fromisoformat(request.remind_time) if request.remind_time else None,
        )
        insert_debt(session, debt)
        return debt_response(debt, today)


def get_debt(session: Session, user_id: int, debt_id: int) -> DebtResponse:
    today = _require_owner_today(session, user_id)
    debt = find_owned_debt(session, user_id, debt_id)
    if debt is None:
        raise DebtNotFound
    return debt_response(debt, today)


def get_debts(session: Session, user_id: int, query: DebtListQuery) -> DebtListResponse:
    today = _require_owner_today(session, user_id)

    total, debts = list_debts(session, user_id, today, query)
    return DebtListResponse(
        total=total,
        items=[debt_response(debt, today) for debt in debts],
    )


def get_debt_summary(
    session: Session, user_id: int, direction: Direction
) -> DebtSummaryResponse:
    today = _require_owner_today(session, user_id)
    totals = get_debt_totals(session, user_id, direction, today)
    return DebtSummaryResponse(
        direction=direction,
        total_remaining=f"{totals.total_remaining:.2f}",
        active_count=totals.active_count,
        overdue_count=totals.overdue_count,
        closed_count=totals.closed_count,
    )
