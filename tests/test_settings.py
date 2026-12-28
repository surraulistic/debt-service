from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, time, timedelta
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import delete

from app.services.reminders import run_reminders
from db.connector import SessionLocal
from db.models import User, UserSettings

PATH = "/api/v1/me/settings"
DEFAULTS = {
    "theme": "system",
    "due_reminders_enabled": True,
    "remind_days_before": [1, 0],
    "remind_time": "09:00",
    "push_enabled": True,
    "email_enabled": False,
    "quiet_hours_enabled": True,
    "quiet_hours_start": "22:00",
    "quiet_hours_end": "09:00",
    "timezone": "Europe/Moscow",
}


def test_settings_require_authentication(client):
    for response in (client.get(PATH), client.patch(PATH, json={"theme": "dark"})):
        assert response.status_code == 401
        assert response.json()["code"] == "unauthorized"


def test_new_account_settings(client, owner):
    response = client.get(PATH)
    assert response.status_code == 200
    assert response.json() == DEFAULTS


def test_settings_update_and_persist_after_login(client, owner):
    changes = {
        "theme": "dark",
        "due_reminders_enabled": False,
        "remind_days_before": [14, 3, 0],
        "remind_time": "12:30",
        "push_enabled": False,
        "email_enabled": True,
        "quiet_hours_enabled": False,
        "quiet_hours_start": "23:15",
        "quiet_hours_end": "08:45",
        "timezone": "Pacific/Kiritimati",
    }
    response = client.patch(PATH, json=changes)
    assert response.status_code == 200
    assert response.json() == changes

    changes["theme"] = "light"
    assert client.patch(PATH, json={"theme": "light"}).json() == changes
    assert client.patch(PATH, json={}).json() == changes
    with SessionLocal() as session:
        user = session.get(User, owner)
        email = user.email
        assert user.settings.remind_time == time(12, 30)
        assert user.settings.quiet_hours_start == time(23, 15)

    login = client.post(
        "/api/v1/auth/login", json={"email": email, "password": "DemoPassword42"}
    )
    assert login.status_code == 200
    client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"
    assert client.get(PATH).json() == changes


@pytest.mark.parametrize(
    "invalid",
    [
        {"theme": "blue"},
        {"theme": None},
        {"due_reminders_enabled": 1},
        {"push_enabled": "true"},
        {"email_enabled": None},
        {"quiet_hours_enabled": 0},
        {"remind_days_before": [4]},
        {"remind_days_before": [True]},
        {"remind_days_before": [1.0]},
        {"remind_days_before": ["1"]},
        {"remind_time": "24:00"},
        {"remind_time": "09:00:00"},
        {"quiet_hours_start": "9:00"},
        {"quiet_hours_end": "10:60"},
        {"timezone": "Invalid/Timezone"},
        {"timezone": "posixrules"},
        {"timezone": "../../etc/passwd"},
        {"timezone": ""},
        {"timezone": "a" * 65},
        {"unknown_field": 1},
    ],
)
def test_invalid_settings_patch_is_atomic(client, owner, invalid):
    response = client.patch(PATH, json={"theme": "dark", **invalid})
    assert response.status_code == 422
    assert response.json()["code"] == "validation_error"
    assert client.get(PATH).json() == DEFAULTS


def test_settings_are_isolated_between_users(client, owner):
    assert client.patch(PATH, json={"theme": "dark"}).status_code == 200
    email = f"settings-other-{uuid4().hex}@example.com"
    try:
        registration = client.post(
            "/api/v1/auth/register",
            json={"name": "Иван", "email": email, "password": "DemoPassword42"},
        )
        assert registration.status_code == 201
        other_headers = {"Authorization": f"Bearer {registration.json()['access_token']}"}
        assert client.get(PATH, headers=other_headers).json() == DEFAULTS
        update = client.patch(PATH, headers=other_headers, json={"theme": "light"})
        assert update.status_code == 200
        invalid = client.patch(PATH, headers=other_headers, json={"user_id": owner})
        assert invalid.status_code == 422
        assert client.get(PATH).json() == {**DEFAULTS, "theme": "dark"}
    finally:
        with SessionLocal.begin() as session:
            session.execute(delete(User).where(User.email == email))


def test_settings_are_created_for_existing_account_without_settings(client, owner):
    with SessionLocal.begin() as session:
        session.execute(delete(UserSettings).where(UserSettings.user_id == owner))
    response = client.get(PATH)
    assert response.status_code == 200
    assert response.json() == DEFAULTS
    with SessionLocal() as session:
        assert session.get(UserSettings, owner) is not None


def test_concurrent_partial_updates_create_missing_settings_once(client, owner):
    with SessionLocal.begin() as session:
        session.execute(delete(UserSettings).where(UserSettings.user_id == owner))
    barrier = Barrier(2)

    def patch(changes):
        barrier.wait(timeout=5)
        return client.patch(PATH, json=changes)

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [
            pool.submit(patch, {"theme": "dark"}),
            pool.submit(patch, {"push_enabled": False}),
        ]
    assert all(future.result().status_code == 200 for future in futures)
    assert client.get(PATH).json() == {**DEFAULTS, "theme": "dark", "push_enabled": False}


def test_reminders_use_saved_settings(client, owner):
    tomorrow = datetime.now(UTC).date() + timedelta(days=1)
    response = client.post(
        "/api/v1/debts",
        json={
            "direction": "i_owe",
            "counterparty_name": "Иван",
            "amount": "100.50",
            "due_date": tomorrow.isoformat(),
        },
    )
    assert response.status_code == 201
    assert client.patch(PATH, json={"due_reminders_enabled": False}).status_code == 200

    now = datetime.combine(tomorrow, time(12), tzinfo=UTC)
    with SessionLocal() as session:
        assert run_reminders(session, now, user_id=owner) == (0, 0)

    response = client.patch(
        PATH,
        json={
            "due_reminders_enabled": True,
            "remind_days_before": [0],
            "remind_time": "12:00",
            "timezone": "UTC",
            "quiet_hours_enabled": False,
        },
    )
    assert response.status_code == 200
    with SessionLocal() as session:
        assert run_reminders(session, now, user_id=owner) == (1, 0)
