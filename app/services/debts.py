from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.errors import (
    DebtAlreadyClosed,
    DebtClosed,
    DebtNotFound,
    InvalidDebtAmount,
    InvalidDueDate,
    InvalidRepaymentAmount,
    Unauthorized,
)
from app.repositories.debts import (
    OwnerCalendar,
    cancel_pending_reminders,
    delete_owned_debt,
    find_owned_debt,
    get_debt_totals,
    get_owner_calendar,
    insert_debt,
    list_debt_notifications,
    list_debts,
    list_repayments,
    owner_exists,
)
from app.schemas.debts import (
    DebtCreate,
    DebtHistoryItem,
    DebtHistoryResponse,
    DebtListQuery,
    DebtListResponse,
    DebtPatch,
    DebtResponse,
    DebtSummaryResponse,
    Direction,
    RepaymentCreate,
    RepaymentResponse,
    RepaymentResultResponse,
)
from db.models import Debt, Notification, Repayment

REMINDER_FIELDS = {"due_date", "remind_enabled", "remind_days_before", "remind_time"}


def _require_owner_calendar(session: Session, user_id: int) -> OwnerCalendar:
    calendar = get_owner_calendar(session, user_id)
    if calendar is None:
        raise Unauthorized
    return calendar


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
        today = _require_owner_calendar(session, user_id).today

        if request.due_date is not None and request.due_date < today:
            raise InvalidDueDate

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
    today = _require_owner_calendar(session, user_id).today
    debt = find_owned_debt(session, user_id, debt_id)
    if debt is None:
        raise DebtNotFound
    return debt_response(debt, today)


def update_debt(
    session: Session, user_id: int, debt_id: int, request: DebtPatch
) -> DebtResponse:
    with session.begin():
        calendar = _require_owner_calendar(session, user_id)
        debt = find_owned_debt(session, user_id, debt_id, for_update=True)
        if debt is None:
            raise DebtNotFound
        if debt.status == "closed":
            raise DebtClosed

        changes = request.model_dump(exclude_unset=True)
        if changes.get("due_date") is not None:
            opened = debt.created_at.astimezone(ZoneInfo(calendar.timezone)).date()
            if changes["due_date"] < opened:
                raise InvalidDueDate
        if changes.get("remind_time"):
            changes["remind_time"] = time.fromisoformat(changes["remind_time"])
        if changes.get("comment") == "":
            changes["comment"] = None
        changes = {k: v for k, v in changes.items() if getattr(debt, k) != v}
        if not changes:
            return debt_response(debt, calendar.today)

        now = datetime.now(UTC)
        if "initial_amount" in changes:
            amount = changes["initial_amount"]
            repaid = debt.initial_amount - debt.remaining_amount
            if amount <= 0 or amount < repaid:
                raise InvalidDebtAmount
            debt.remaining_amount = amount - repaid
            if debt.remaining_amount == 0:
                debt.status = "closed"
                debt.closed_at = now

        for field, value in changes.items():
            setattr(debt, field, value)
        debt.updated_at = now
        if debt.status == "closed" or REMINDER_FIELDS.intersection(changes):
            cancel_pending_reminders(session, debt.id)
        session.flush()
        return debt_response(debt, calendar.today)


def delete_debt(session: Session, user_id: int, debt_id: int) -> None:
    with session.begin():
        if delete_owned_debt(session, user_id, debt_id):
            return
        if not owner_exists(session, user_id):
            raise Unauthorized
        raise DebtNotFound


def get_debts(session: Session, user_id: int, query: DebtListQuery) -> DebtListResponse:
    today = _require_owner_calendar(session, user_id).today

    total, debts = list_debts(session, user_id, today, query)
    return DebtListResponse(
        total=total,
        items=[debt_response(debt, today) for debt in debts],
    )


def get_debt_summary(
    session: Session, user_id: int, direction: Direction
) -> DebtSummaryResponse:
    today = _require_owner_calendar(session, user_id).today
    totals = get_debt_totals(session, user_id, direction, today)
    return DebtSummaryResponse(
        direction=direction,
        total_remaining=f"{totals.total_remaining:.2f}",
        active_count=totals.active_count,
        overdue_count=totals.overdue_count,
        closed_count=totals.closed_count,
    )


def record_repayment(
    session: Session, user_id: int, debt_id: int, request: RepaymentCreate
) -> RepaymentResultResponse:
    with session.begin():
        today = _require_owner_calendar(session, user_id).today
        debt = find_owned_debt(session, user_id, debt_id, for_update=True)
        if debt is None:
            raise DebtNotFound
        if debt.status == "closed":
            raise DebtAlreadyClosed

        if request.mode == "full":
            amount = debt.remaining_amount
        else:
            amount = request.amount
            if amount is None or not 0 < amount < debt.remaining_amount:
                raise InvalidRepaymentAmount

        now = datetime.now(UTC)
        repayment = Repayment(
            debt_id=debt.id,
            amount=amount,
            repayment_date=request.repayment_date,
            note=request.note or None,
            created_at=now,
        )
        session.add(repayment)
        debt.remaining_amount -= amount
        debt.updated_at = now
        if debt.remaining_amount == 0:
            debt.status = "closed"
            debt.closed_at = now
            cancel_pending_reminders(session, debt.id)
        session.flush()

        paid = f"{amount:.2f}".replace(".", ",")
        remaining = f"{debt.remaining_amount:.2f}".replace(".", ",")
        session.add(
            Notification(
                user_id=user_id,
                debt_id=debt.id,
                event_type="repayment_recorded",
                title=f"Записан возврат · {debt.counterparty_name}",
                body=(
                    f"Возвращено {paid} ₽. Долг закрыт."
                    if debt.status == "closed"
                    else f"Возвращено {paid} ₽. Осталось {remaining} ₽."
                ),
                dedup_key=f"debt:{debt.id}:repayment:{repayment.id}",
                created_at=now,
            )
        )

        return RepaymentResultResponse(
            repayment=RepaymentResponse(
                id=repayment.id,
                debt_id=repayment.debt_id,
                amount=f"{repayment.amount:.2f}",
                repayment_date=repayment.repayment_date,
                note=repayment.note,
                created_at=repayment.created_at,
            ),
            debt=debt_response(debt, today),
        )


def get_debt_history(session: Session, user_id: int, debt_id: int) -> DebtHistoryResponse:
    calendar = _require_owner_calendar(session, user_id)
    debt = find_owned_debt(session, user_id, debt_id)
    if debt is None:
        raise DebtNotFound

    zone = ZoneInfo(calendar.timezone)
    items = [
        DebtHistoryItem(
            id=f"rep_{repayment.id}",
            kind="repayment",
            title="Записан возврат",
            amount=f"{repayment.amount:.2f}",
            note=repayment.note,
            event_date=repayment.repayment_date,
            created_at=repayment.created_at.astimezone(UTC),
        )
        for repayment in list_repayments(session, debt.id)
    ]
    for notification in list_debt_notifications(session, debt.id):
        items.append(
            DebtHistoryItem(
                id=f"notif_{notification.id}",
                kind="overdue" if notification.event_type == "overdue" else "reminder_sent",
                title=notification.title,
                note=notification.body,
                event_date=notification.created_at.astimezone(zone).date(),
                created_at=notification.created_at.astimezone(UTC),
            )
        )

    # Просрочка наступает и при отключённых напоминаниях.
    end_date = debt.closed_at.astimezone(zone).date() if debt.closed_at else calendar.today
    if debt.due_date and debt.due_date < end_date and not any(
        item.kind == "overdue" and item.event_date > debt.due_date for item in items
    ):
        first_day = debt.due_date + timedelta(days=1)
        midnight = datetime.combine(first_day, time.min, tzinfo=zone).astimezone(UTC)
        items.append(
            DebtHistoryItem(
                id=f"overdue_{debt.id}_{first_day}",
                kind="overdue",
                title="Срок возврата истёк",
                event_date=first_day,
                created_at=max(midnight, debt.created_at.astimezone(UTC)),
            )
        )

    items.append(
        DebtHistoryItem(
            id=f"created_{debt.id}",
            kind="debt_created",
            title="Долг создан",
            amount=f"{debt.initial_amount:.2f}",
            note=debt.comment,
            event_date=debt.created_at.astimezone(zone).date(),
            created_at=debt.created_at.astimezone(UTC),
        )
    )
    items.sort(key=lambda item: item.created_at, reverse=True)
    return DebtHistoryResponse(items=items)
