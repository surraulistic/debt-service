import logging
from datetime import UTC, datetime, timedelta
from typing import NamedTuple
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy.orm import Session

from app.repositories.reminders import (
    lock_reminder_batch,
    insert_reminder_notifications,
)
from db.models import Debt, ScheduledReminder, UserSettings

logger = logging.getLogger(__name__)


class ReminderResult(NamedTuple):
    created: int
    errors: int


def _after_quiet_hours(local: datetime, settings: UserSettings) -> datetime:
    if not settings.quiet_hours_enabled:
        return local
    start, end = settings.quiet_hours_start, settings.quiet_hours_end
    clock = local.time()
    if start <= clock < end or (start > end and clock < end):
        return datetime.combine(local.date(), end, local.tzinfo)
    if start > end and clock >= start:
        return datetime.combine(local.date() + timedelta(days=1), end, local.tzinfo)
    return local


def _schedule(
    debt: Debt, settings: UserSettings, now: datetime
) -> dict[tuple[str, int], datetime]:
    if (
        debt.status != "active"
        or debt.due_date is None
        or not settings.due_reminders_enabled
        or debt.remind_enabled is False
    ):
        return {}

    days = debt.remind_days_before
    if days is None:
        days = settings.remind_days_before
    if not days:
        return {}

    zone = ZoneInfo(settings.timezone)
    local_now = now.astimezone(zone)
    allowed_at = _after_quiet_hours(local_now, settings)
    clock = debt.remind_time or settings.remind_time
    offsets = {("before_due" if day else "on_due", day): -day for day in days}
    offsets["overdue_first_day", 0] = 1

    schedule = {}
    for key, offset in offsets.items():
        day = debt.due_date + timedelta(days=offset)
        local = _after_quiet_hours(datetime.combine(day, clock, zone), settings)
        if local.date() < local_now.date():
            continue
        scheduled = local.astimezone(UTC)
        if scheduled <= now and allowed_at != local_now:
            # Если запуск опоздал, не выпускаем событие посреди тихих часов.
            if allowed_at.date() != local_now.date():
                continue
            scheduled = allowed_at.astimezone(UTC)
        schedule[key] = scheduled
    return schedule


def _notification(debt: Debt, reminder: ScheduledReminder, now: datetime) -> dict:
    if reminder.trigger_type == "before_due":
        event_type, title = "reminder_before", "Скоро возврат"
        key = f"due_before_{reminder.days_before}d"
    elif reminder.trigger_type == "on_due":
        event_type, title = "reminder_due", "Срок возврата"
        key = "on_due"
    else:
        event_type, title = "overdue", "Срок возврата истёк"
        key = "overdue"

    direction = "Я должен" if debt.direction == "i_owe" else "Мне должны"
    return {
        "user_id": debt.user_id,
        "debt_id": debt.id,
        "event_type": event_type,
        "title": f"{title} · {debt.counterparty_name}",
        "body": f"{direction} {debt.remaining_amount:.2f} ₽. Срок возврата {debt.due_date:%d.%m.%Y}.",
        "dedup_key": f"debt:{debt.id}:{key}:{debt.due_date}",
        "created_at": now,
    }


def _reconcile(
    debt: Debt, schedule: dict[tuple[str, int], datetime], now: datetime
) -> list[dict]:
    existing = {}
    for reminder in debt.scheduled_reminders:
        key = reminder.trigger_type, reminder.days_before
        if reminder.target_due_date == debt.due_date and key in schedule:
            existing[key] = reminder
        elif reminder.status == "pending":
            reminder.status = "cancelled"

    events = []
    for key, remind_at in schedule.items():
        reminder = existing.get(key)
        if reminder is None:
            reminder = ScheduledReminder(
                trigger_type=key[0],
                days_before=key[1],
                target_due_date=debt.due_date,
                status="pending",
            )
            debt.scheduled_reminders.append(reminder)
        elif reminder.status == "sent":
            continue
        reminder.remind_at = remind_at
        if remind_at <= now:
            events.append(_notification(debt, reminder, now))
            reminder.status = "sent"
            reminder.sent_at = now
    return events


def run_reminders(
    session: Session, now: datetime, *, user_id: int | None = None
) -> ReminderResult:
    now = now.astimezone(UTC)
    cursor = created = errors = 0
    while True:
        with session.begin():
            batch = lock_reminder_batch(session, now.date(), cursor, user_id)
            if not batch:
                break
            events = []
            for debt, settings in batch:
                cursor = debt.id
                try:
                    schedule = _schedule(debt, settings, now)
                except (ZoneInfoNotFoundError, ValueError, OverflowError) as exc:
                    logger.error(
                        "Invalid reminder schedule for debt_id=%s (%s)",
                        debt.id,
                        type(exc).__name__,
                    )
                    errors += 1
                    continue
                events.extend(_reconcile(debt, schedule, now))
            sent_ids = insert_reminder_notifications(session, events)
        created += len(sent_ids)
        for debt_id in sent_ids:
            logger.info("Reminder created for debt_id=%s", debt_id)
    return ReminderResult(created, errors)
