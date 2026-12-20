from datetime import UTC, datetime, timedelta
from secrets import token_urlsafe
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from app.main import app
from db.connector import SessionLocal
from db.models import Debt, User, UserSettings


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


@pytest.fixture
def portfolio(owner):
    now = datetime.now(UTC)
    zone = "Pacific/Kiritimati"
    today = now.astimezone(ZoneInfo(zone)).date()
    with SessionLocal.begin() as session:
        session.get(UserSettings, owner).timezone = zone
        other = User(
            name="Иван", email=f"{uuid4().hex}@example.com", password_hash="unused"
        )
        session.add(other)
        session.flush()
        other_id = other.id

        debts = []
        for index, (name, days, balance) in enumerate(
            [
                ("Анна", -1, 200),
                ("Борис", 0, 100),
                ("Вера", 3, 500),
                ("Георгий", 4, 300),
                ("Дарья", None, 400),
                ("Елена", -5, 0),
                ("Чужой долг", 0, 600),
            ]
        ):
            debts.append(
                Debt(
                    user_id=other_id if name == "Чужой долг" else owner,
                    direction="owed_to_me" if name == "Борис" else "i_owe",
                    counterparty_name=name,
                    comment="Билеты 50%_скидка" if name == "Борис" else None,
                    initial_amount=600,
                    remaining_amount=balance,
                    due_date=today + timedelta(days=days) if days is not None else None,
                    created_at=now - timedelta(days=10 - index),
                    status="active" if balance else "closed",
                    closed_at=None if balance else now,
                )
            )
        session.add_all(debts)
        session.flush()
        debt_ids = {debt.counterparty_name: debt.id for debt in debts}
    try:
        yield debt_ids
    finally:
        with SessionLocal.begin() as session:
            session.execute(delete(User).where(User.id == other_id))
