from datetime import date, timedelta
from decimal import Decimal
from typing import NamedTuple

from sqlalchemy import Date, cast, func, or_, select
from sqlalchemy.orm import Session

from app.schemas.debts import DebtListQuery, Direction
from db.models import Debt, User, UserSettings


def get_owner_today(session: Session, user_id: int) -> date | None:
    timezone = func.coalesce(UserSettings.timezone, "Europe/Moscow")
    statement = (
        select(cast(func.timezone(timezone, func.now()), Date))
        .select_from(User)
        .outerjoin(UserSettings, UserSettings.user_id == User.id)
        .where(User.id == user_id)
    )
    return session.scalar(statement)


def insert_debt(session: Session, debt: Debt) -> None:
    session.add(debt)
    session.flush()


def find_owned_debt(session: Session, user_id: int, debt_id: int) -> Debt | None:
    return session.scalar(
        select(Debt).where(Debt.id == debt_id, Debt.user_id == user_id)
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
