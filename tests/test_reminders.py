from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, time, timedelta
from threading import Barrier

import pytest
from sqlalchemy import select

from app.services.reminders import run_reminders
from db.connector import SessionLocal
from db.models import Debt, Notification, ScheduledReminder, UserSettings

PATH = "/api/v1/debts"
NOW = datetime(2026, 12, 15, 6, tzinfo=UTC)
DAY = timedelta(days=1)


def create_debt(client, **options):
    due_date = options.pop("due_date", "2026-12-16")
    response = client.post(
        PATH,
        json={
            "direction": "i_owe",
            "counterparty_name": "Иван",
            "amount": "100.50",
            **options,
        },
    )
    assert response.status_code == 201
    debt_id = response.json()["id"]
    # Сценарии планировщика привязаны к фиксированным датам, включая переход на летнее время.
    with SessionLocal.begin() as session:
        debt = session.get(Debt, debt_id)
        debt.created_at = datetime(2026, 1, 1, tzinfo=UTC)
        debt.due_date = date.fromisoformat(due_date) if due_date else None
    return debt_id


def run(owner, now=NOW):
    with SessionLocal() as session:
        return run_reminders(session, now, user_id=owner)


def reminders(debt_id, status="pending"):
    with SessionLocal() as session:
        return list(
            session.scalars(
                select(ScheduledReminder)
                .where(
                    ScheduledReminder.debt_id == debt_id,
                    ScheduledReminder.status == status,
                )
                .order_by(ScheduledReminder.remind_at)
            )
        )


def events(owner):
    with SessionLocal() as session:
        return list(
            session.scalars(
                select(Notification)
                .where(Notification.user_id == owner)
                .order_by(Notification.id)
            )
        )


def test_multiple_intervals_and_history(client, owner, caplog):
    debt_id = create_debt(client, remind_days_before=[3, 1, 1, 0])
    caplog.set_level("INFO")
    assert run(owner, NOW - 2 * DAY - timedelta(minutes=1)) == (0, 0)
    assert len(reminders(debt_id)) == 4
    for offset in [-2, 0, 1, 2]:
        now = NOW + offset * DAY
        assert run(owner, now) == (1, 0)
        assert run(owner, now + timedelta(minutes=5)) == (0, 0)

    assert not reminders(debt_id)
    assert all(r.sent_at == r.remind_at for r in reminders(debt_id, "sent"))
    assert [event.event_type for event in events(owner)] == [
        "reminder_before",
        "reminder_before",
        "reminder_due",
        "overdue",
    ]
    assert caplog.text.count(f"Reminder created for debt_id={debt_id}") == 4
    history = client.get(f"{PATH}/{debt_id}/history").json()["items"]
    assert sum(item["kind"] == "reminder_sent" for item in history) == 3
    assert sum(item["kind"] == "overdue" for item in history) == 1


def test_disabled_and_undated_debts(client, owner):
    ids = [
        create_debt(client, due_date=None),
        create_debt(client, remind_enabled=False),
        create_debt(client, remind_days_before=[]),
        create_debt(client, due_date="2026-12-11"),
    ]
    active = create_debt(client, remind_enabled=True)
    assert run(owner, NOW - DAY) == (0, 0)
    assert reminders(active)
    assert not any(reminders(debt_id) for debt_id in ids)
    with SessionLocal.begin() as session:
        session.get(UserSettings, owner).due_reminders_enabled = False
    assert run(owner) == (0, 0)
    assert not reminders(active)
    assert not events(owner)


def test_settings_and_debt_override(client, owner):
    inherited = create_debt(client)
    custom = create_debt(client, remind_days_before=[1], remind_time="07:00")
    assert run(owner, NOW - DAY) == (0, 0)
    with SessionLocal.begin() as session:
        settings = session.get(UserSettings, owner)
        settings.timezone = "Pacific/Kiritimati"
        settings.remind_days_before = [0]
        settings.remind_time = time(12)
        settings.push_enabled = False

    # 09:00 местного времени после тихих часов приходится на предыдущую дату в UTC.
    at_nine = datetime(2026, 12, 14, 19, tzinfo=UTC)
    assert run(owner, at_nine - timedelta(minutes=1)) == (0, 0)
    assert reminders(custom)[0].remind_at == at_nine
    assert [r.trigger_type for r in reminders(inherited)] == [
        "on_due",
        "overdue_first_day",
    ]
    assert reminders(inherited)[0].remind_at == at_nine + DAY + timedelta(hours=3)
    assert run(owner, at_nine) == (1, 0)
    assert events(owner)[0].debt_id == custom


def test_quiet_hours_cross_midnight(client, owner):
    debt_id = create_debt(client, remind_time="22:00", remind_days_before=[3])
    assert run(owner, datetime(2026, 12, 13, 19, tzinfo=UTC)) == (0, 0)
    assert reminders(debt_id)[0].remind_at == NOW - DAY
    assert run(owner, NOW - DAY) == (1, 0)


def test_missed_days_and_late_job_in_quiet_hours(client, owner):
    debt_id = create_debt(client, remind_days_before=[3, 1, 0])
    assert run(owner, NOW - 3 * DAY) == (0, 0)
    assert run(owner, NOW + timedelta(hours=14)) == (0, 0)
    assert run(owner, NOW + DAY) == (1, 0)
    assert [event.event_type for event in events(owner)] == ["reminder_due"]
    assert len(reminders(debt_id, "cancelled")) == 2


@pytest.mark.parametrize("action", ["remove_date", "close", "delete"])
def test_reschedule_and_cancel(client, owner, action):
    debt_id = create_debt(client)
    url = f"{PATH}/{debt_id}"
    assert run(owner, NOW - DAY) == (0, 0)
    assert client.patch(url, json={"due_date": "2026-12-17"}).status_code == 200
    assert run(owner) == (0, 0)
    assert reminders(debt_id)[0].remind_at == NOW + DAY
    if action == "remove_date":
        assert client.patch(url, json={"due_date": None}).status_code == 200
    elif action == "close":
        response = client.post(
            f"{url}/repayments",
            json={
                "mode": "full",
                "repayment_date": date.today().isoformat(),
            },
        )
        assert response.status_code == 201
    else:
        assert client.delete(url).status_code == 204
    assert run(owner, NOW + DAY) == (0, 0)
    assert not reminders(debt_id)
    expected = ["repayment_recorded"] if action == "close" else []
    assert [event.event_type for event in events(owner)] == expected


def test_concurrent_jobs(client, owner):
    debt_id = create_debt(client)
    barrier = Barrier(2)

    def start():
        barrier.wait(timeout=5)
        return run(owner).created

    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = [pool.submit(start) for _ in range(2)]
    assert sum(job.result() for job in jobs) == 1
    assert len(events(owner)) == len(reminders(debt_id, "sent")) == 1


def test_locked_debt_is_retried_next_run(client, owner):
    debt_id = create_debt(client)
    with SessionLocal.begin() as session:
        debt = session.get(Debt, debt_id, with_for_update=True)
        debt.remaining_amount = 50
        assert run(owner) == (0, 0)
    assert run(owner) == (1, 0)
    assert "50.00" in events(owner)[0].body


def test_invalid_timezone_is_logged_and_can_be_fixed(client, owner, caplog):
    debt_id = create_debt(client)
    with SessionLocal.begin() as session:
        session.get(UserSettings, owner).timezone = "Unknown/City"
    assert run(owner) == (0, 1)
    assert f"debt_id={debt_id}" in caplog.text
    assert not events(owner)
    with SessionLocal.begin() as session:
        session.get(UserSettings, owner).timezone = "Europe/Moscow"
    assert run(owner) == (1, 0)


def test_notification_failure_rolls_back_sent_status(client, owner, monkeypatch):
    debt_id = create_debt(client)
    run(owner, NOW - DAY)

    def fail(session, events):
        session.flush()
        raise RuntimeError("failed to write events")

    with monkeypatch.context() as patch:
        patch.setattr("app.services.reminders.insert_reminder_notifications", fail)
        with pytest.raises(RuntimeError, match="failed to write events"):
            run(owner)
    assert len(reminders(debt_id)) == 3
    assert not events(owner)
    assert run(owner) == (1, 0)


def test_existing_notification_does_not_repeat(client, owner):
    debt_id = create_debt(client)
    with SessionLocal.begin() as session:
        session.add(
            Notification(
                user_id=owner,
                debt_id=debt_id,
                event_type="reminder_before",
                title="Скоро возврат",
                body="Срок возврата завтра",
                dedup_key=f"debt:{debt_id}:due_before_1d:2026-12-16",
            )
        )
    assert run(owner) == (0, 0)
    assert len(reminders(debt_id, "sent")) == 1
    assert len(events(owner)) == 1


def test_daylight_saving_uses_local_calendar(client, owner):
    debt_id = create_debt(client, due_date="2026-03-29")
    with SessionLocal.begin() as session:
        session.get(UserSettings, owner).timezone = "Europe/Berlin"
    assert run(owner, datetime(2026, 3, 27, tzinfo=UTC)) == (0, 0)
    assert [r.remind_at for r in reminders(debt_id)] == [
        datetime(2026, 3, 28, 8, tzinfo=UTC),
        datetime(2026, 3, 29, 7, tzinfo=UTC),
        datetime(2026, 3, 30, 7, tzinfo=UTC),
    ]


def test_changing_time_does_not_repeat_sent_reminder(client, owner):
    debt_id = create_debt(client)
    assert run(owner) == (1, 0)
    response = client.patch(f"{PATH}/{debt_id}", json={"remind_time": "12:00"})
    assert response.status_code == 200
    assert run(owner, NOW + timedelta(hours=3)) == (0, 0)
    assert len(events(owner)) == 1
    assert reminders(debt_id)[0].remind_at == NOW + DAY + timedelta(hours=3)
