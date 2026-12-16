from secrets import token_urlsafe
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from app.main import app
from db.connector import SessionLocal
from db.models import User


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
