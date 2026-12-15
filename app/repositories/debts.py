from datetime import date

from sqlalchemy import Date, cast, func, select
from sqlalchemy.orm import Session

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
