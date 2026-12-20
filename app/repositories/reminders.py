from datetime import date, timedelta

from sqlalchemy import and_, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, selectinload

from db.models import Debt, Notification, ScheduledReminder, UserSettings


def lock_reminder_batch(
    session: Session, today_utc: date, after_id: int, user_id: int | None
) -> list[tuple[Debt, UserSettings]]:
    # До 30 дней до срока, первый день просрочки, перенос тихих часов и запас на часовой пояс.
    window = Debt.due_date.between(
        today_utc - timedelta(days=3), today_utc + timedelta(days=31)
    )
    statement = (
        select(Debt, UserSettings)
        .join(UserSettings, UserSettings.user_id == Debt.user_id)
        .where(
            Debt.id > after_id,
            or_(
                and_(
                    Debt.status == "active",
                    window,
                    UserSettings.due_reminders_enabled,
                    Debt.remind_enabled.is_not(False),
                ),
                Debt.scheduled_reminders.any(ScheduledReminder.status == "pending"),
            ),
        )
        .options(
            selectinload(
                Debt.scheduled_reminders.and_(
                    ScheduledReminder.status.in_(("pending", "sent"))
                )
            )
        )
        .order_by(Debt.id)
        .limit(100)
        .with_for_update(skip_locked=True)
    )
    if user_id is not None:
        statement = statement.where(Debt.user_id == user_id)
    return [(debt, settings) for debt, settings in session.execute(statement)]


def insert_reminder_notifications(session: Session, events: list[dict]) -> list[int]:
    if not events:
        return []
    statement = (
        insert(Notification)
        .values(events)
        .on_conflict_do_nothing(index_elements=["user_id", "dedup_key"])
        .returning(Notification.debt_id)
    )
    return list(session.scalars(statement))
