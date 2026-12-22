from datetime import UTC, datetime, time

from sqlalchemy.orm import Session

from app.errors import Unauthorized
from app.repositories.settings import get_or_create_settings
from app.schemas.me import UserSettingsPatch, UserSettingsResponse


def get_user_settings(session: Session, user_id: int) -> UserSettingsResponse:
    with session.begin():
        settings = get_or_create_settings(session, user_id)
        if settings is None:
            raise Unauthorized
        return UserSettingsResponse.model_validate(settings)


def update_user_settings(
    session: Session, user_id: int, request: UserSettingsPatch
) -> UserSettingsResponse:
    with session.begin():
        settings = get_or_create_settings(session, user_id, for_update=True)
        if settings is None:
            raise Unauthorized

        changes = request.model_dump(exclude_unset=True)
        for field in ("remind_time", "quiet_hours_start", "quiet_hours_end"):
            if field in changes:
                changes[field] = time.fromisoformat(changes[field])
        for field, value in changes.items():
            setattr(settings, field, value)
        if changes:
            settings.updated_at = datetime.now(UTC)
        return UserSettingsResponse.model_validate(settings)
