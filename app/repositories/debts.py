from datetime import date, timedelta
from decimal import Decimal
from typing import NamedTuple

from sqlalchemy import Date, cast, delete, func, or_, select, update
from sqlalchemy.orm import Session

from app.schemas.debts import DebtListQuery, Direction
from db.models import Debt, Notification, Repayment, ScheduledReminder, User, UserSettings


class OwnerCalendar(NamedTuple):
    today: date
    timezone: str


def get_owner_calendar(session: Session, user_id: int) -> OwnerCalendar | None:
    timezone = func.coalesce(UserSettings.timezone, "Europe/Moscow")
    statement = (
        select(cast(func.timezone(timezone, func.now()), Date), timezone)
        .select_from(User)
        .outerjoin(UserSettings, UserSettings.user_id == User.id)
        .where(User.id == user_id)
    )
    row = session.execute(statement).one_or_none()
    return OwnerCalendar(*row) if row else None


def insert_debt(session: Session, debt: Debt) -> None:
    session.add(debt)
    session.flush()


def find_owned_debt(
    session: Session, user_id: int, debt_id: int, *, for_update: bool = False
) -> Debt | None:
    statement = select(Debt).where(Debt.id == debt_id, Debt.user_id == user_id)
    if for_update:
        statement = statement.with_for_update()
    return session.scalar(statement)


def delete_owned_debt(session: Session, user_id: int, debt_id: int) -> bool:
    statement = (
        delete(Debt)
        .where(Debt.id == debt_id, Debt.user_id == user_id)
        .returning(Debt.id)
    )
    return session.scalar(statement) is not None


def owner_exists(session: Session, user_id: int) -> bool:
    return session.scalar(select(User.id).where(User.id == user_id)) is not None


def list_repayments(session: Session, debt_id: int) -> list[Repayment]:
    statement = (
        select(Repayment)
        .where(Repayment.debt_id == debt_id)
        .order_by(Repayment.id.desc())
    )
    return list(session.scalars(statement))


def list_debt_notifications(session: Session, debt_id: int) -> list[Notification]:
    statement = (
        select(Notification)
        .where(
            Notification.debt_id == debt_id,
            Notification.event_type.in_(("overdue", "reminder_before", "reminder_due")),
        )
        .order_by(Notification.id.desc())
    )
    return list(session.scalars(statement))


def cancel_pending_reminders(session: Session, debt_id: int) -> None:
    session.execute(
        update(ScheduledReminder)
        .where(ScheduledReminder.debt_id == debt_id, ScheduledReminder.status == "pending")
        .values(status="cancelled")
    )


def list_debts(
    session: Session, user_id: int, today: date, query: DebtListQuery
) -> tuple[int, list[Debt]]:
    state = "closed" if query.status == "closed" else "active"
    if query.status and query.state and query.state != state:
        return 0, []

    filters = [Debt.user_id == user_id, Debt.status == (query.state or state)]
    if query.direction:
        filters.append(Debt.direction == query.direction)

    soon = today + timedelta(days=3)
    if query.status == "active":
        filters.append(or_(Debt.due_date.is_(None), Debt.due_date >= today))
    elif query.status == "overdue":
        filters.append(Debt.due_date < today)
    elif query.status == "due_soon":
        filters.append(Debt.due_date.between(today, soon))
    elif query.status == "in_time":
        filters.append(Debt.due_date > soon)
    elif query.status == "no_due_date":
        filters.append(Debt.due_date.is_(None))

    search = query.search.strip().lower()
    if search:
        # В локали C обычный lower не меняет регистр кириллицы.
        name = func.lower(Debt.counterparty_name.collate("und-x-icu"))
        comment = func.lower(Debt.comment.collate("und-x-icu"))
        filters.append(
            or_(
                name.contains(search, autoescape=True),
                comment.contains(search, autoescape=True),
            )
        )

    order = {
        "due_date_asc": Debt.due_date.asc().nulls_last(),
        "due_date_desc": Debt.due_date.desc().nulls_last(),
        "created_desc": Debt.created_at.desc(),
        "amount_desc": Debt.remaining_amount.desc(),
    }[query.sort]
    statement = (
        select(Debt, func.count().over())
        .where(*filters)
        .order_by(order, Debt.id)
        .limit(query.limit)
        .offset(query.offset)
    )
    rows = session.execute(statement).all()
    if rows:
        return rows[0][1], [debt for debt, _ in rows]

    # За последней страницей нет строки, из которой можно прочитать оконный COUNT.
    if query.offset:
        total = session.execute(
            select(func.count()).select_from(Debt).where(*filters)
        ).scalar_one()
        return total, []
    return 0, []


class DebtTotals(NamedTuple):
    total_remaining: Decimal
    active_count: int
    overdue_count: int
    closed_count: int


def get_debt_totals(
    session: Session, user_id: int, direction: Direction, today: date
) -> DebtTotals:
    active = Debt.status == "active"
    statement = select(
        func.coalesce(func.sum(Debt.remaining_amount).filter(active), 0),
        func.count().filter(active),
        func.count().filter(active, Debt.due_date < today),
        func.count().filter(Debt.status == "closed"),
    ).where(Debt.user_id == user_id, Debt.direction == direction)
    return DebtTotals(*session.execute(statement).one())
