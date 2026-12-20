from datetime import datetime, time, timedelta
from decimal import Decimal
from secrets import token_urlsafe
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.main import app
from db.connector import SessionLocal
from db.models import Debt, ScheduledReminder, User, UserSettings

PATH = "/api/v1/debts"
PAYLOAD = {"direction": "i_owe", "counterparty_name": "Анна", "amount": "2500.50"}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", token_urlsafe(32))
    with TestClient(app) as client:
        yield client


@pytest.fixture
def owner(client):
    email = f"debt-{uuid4().hex}@example.com"
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "name": "Алексей", "password": "DemoPassword42"},
    )
    assert response.status_code == 201
    account = response.json()
    client.headers["Authorization"] = f"Bearer {account['access_token']}"
    try:
        yield account["user"]["id"]
    finally:
        with SessionLocal.begin() as session:
            session.execute(delete(User).where(User.email == email))


def test_create_debt_without_due_date(client, owner):
    response = client.post(PATH, json=PAYLOAD)
    assert response.status_code == 201
    body = response.json()
    assert body == {
        "id": body["id"],
        "direction": "i_owe",
        "counterparty_name": "Анна",
        "initial_amount": "2500.50",
        "remaining_amount": "2500.50",
        "repaid_amount": "0.00",
        "due_date": None,
        "comment": None,
        "status": "active",
        "overdue_days": 0,
        "remind_enabled": None,
        "remind_days_before": None,
        "remind_time": None,
        "created_at": body["created_at"],
        "updated_at": body["created_at"],
        "closed_at": None,
    }
    assert body["created_at"].endswith("Z")
    with SessionLocal() as session:
        debt = session.get(Debt, body["id"])
        assert debt.user_id == owner
        assert debt.initial_amount == debt.remaining_amount == Decimal("2500.50")
        assert session.scalar(
            select(ScheduledReminder.id).where(ScheduledReminder.debt_id == debt.id)
        ) is None


def test_overdue_uses_owner_date_and_preserves_settings(client, owner):
    zone = "Pacific/Kiritimati"
    with SessionLocal.begin() as session:
        session.get(UserSettings, owner).timezone = zone
    due_date = datetime.now(ZoneInfo(zone)).date() - timedelta(days=2)
    payload = {
        "direction": "owed_to_me",
        "counterparty_name": "  Мария  ",
        "amount": 12.5,
        "due_date": due_date.isoformat(),
        "comment": "  За билеты  ",
        "remind_enabled": True,
        "remind_days_before": [3, 1, 0],
        "remind_time": "08:05",
    }
    response = client.post(PATH, json=payload)
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "overdue"
    assert body["overdue_days"] == 2
    assert body["initial_amount"] == body["remaining_amount"] == "12.50"
    assert body["counterparty_name"] == "Мария"
    assert body["comment"] == "За билеты"
    for field in ("direction", "due_date", "remind_enabled", "remind_days_before", "remind_time"):
        assert body[field] == payload[field]
    with SessionLocal() as session:
        debt = session.get(Debt, body["id"])
        assert debt.status == "active"
        assert debt.remind_time == time(8, 5)
        assert debt.remind_days_before == [3, 1, 0]


def test_requires_authentication(client):
    response = client.post(PATH, json=PAYLOAD)
    assert response.status_code == 401
    assert response.json()["code"] == "unauthorized"


def test_invalid_debts_are_not_saved(client, owner):
    for field, value in [
        ("user_id", owner + 1),
        ("direction", "other"),
        ("counterparty_name", "  "),
        ("counterparty_name", "а" * 121),
        ("amount", 0),
        ("amount", -1),
        ("amount", "0.001"),
        ("amount", "10000000000.00"),
        ("due_date", "2026-02-29"),
        ("due_date", "1672531200"),
        ("remind_days_before", [4]),
        ("remind_days_before", [True]),
        ("remind_time", "24:00"),
        ("remind_time", "09:00:00"),
    ]:
        response = client.post(PATH, json={**PAYLOAD, field: value})
        assert response.status_code == 422, (field, value)
        body = response.json()
        assert body["code"] == "validation_error"
        assert body["details"][0]["field"].split(".")[0] == field

    with SessionLocal() as session:
        assert session.scalar(select(Debt.id).where(Debt.user_id == owner)) is None


def test_due_today_is_active(client, owner):
    today = datetime.now(ZoneInfo("Europe/Moscow")).date()
    response = client.post(
        PATH,
        json={
            **PAYLOAD,
            "amount": "9999999999.99",
            "due_date": today.isoformat(),
            "remind_enabled": False,
            "comment": " ",
        },
    )
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "active"
    assert body["overdue_days"] == 0
    assert body["remaining_amount"] == "9999999999.99"
    assert body["comment"] is None
    assert body["remind_enabled"] is False


def test_deleted_account_cannot_create_debt(client, owner):
    with SessionLocal.begin() as session:
        session.execute(delete(User).where(User.id == owner))
    response = client.post(PATH, json=PAYLOAD)
    assert response.status_code == 401
    assert response.json()["code"] == "unauthorized"
