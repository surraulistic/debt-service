from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from db.models import User, UserSettings


def get_or_create_settings(
    session: Session, user_id: int, *, for_update: bool = False
) -> UserSettings | None:
    statement = select(UserSettings).where(UserSettings.user_id == user_id)
    if for_update:
        statement = statement.with_for_update()

    settings = session.scalar(statement)
    if settings is not None:
        return settings

    # Восстанавливаем значения по умолчанию для ранее созданных аккаунтов.
    session.execute(
        insert(UserSettings)
        .from_select(["user_id"], select(User.id).where(User.id == user_id))
        .on_conflict_do_nothing(index_elements=[UserSettings.user_id])
    )
    return session.scalar(statement)
