from datetime import UTC, datetime, timedelta
from hashlib import sha256
from secrets import token_urlsafe
from uuid import uuid4

import jwt
import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.main import app
from db.connector import SessionLocal
from db.models import RefreshToken, User

LOGIN_PATH = "/api/v1/auth/login"
PASSWORD = "Legacy pass"


@pytest.fixture
def auth_client(monkeypatch):
    secret = token_urlsafe(32)
    monkeypatch.setenv("JWT_SECRET", secret)
    with TestClient(app) as client:
        yield client, secret


@pytest.fixture
def account():
    email = f"Login-{uuid4().hex}@example.com"
    with SessionLocal.begin() as session:
        user = User(
            name="Алексей", email=email, password_hash=PasswordHasher().hash(PASSWORD)
        )
        session.add(user)
        session.flush()
        user_id = user.id

    yield user_id, email

    with SessionLocal.begin() as session:
        session.execute(delete(User).where(User.id == user_id))


def test_login_creates_session_for_existing_account(auth_client, account):
    client, secret = auth_client
    user_id, email = account
    response = client.post(
        LOGIN_PATH, json={"email": f" {email.upper()} ", "password": PASSWORD}
    )

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"access_token", "refresh_token", "token_type", "user"}
    assert body["token_type"] == "bearer"
    assert set(body["user"]) == {"id", "name", "email", "created_at"}
    assert body["user"]["id"] == user_id
    assert body["user"]["email"] == email
    claims = jwt.decode(body["access_token"], secret, algorithms=["HS256"])
    assert claims["sub"] == str(user_id)
    assert claims["exp"] - claims["iat"] == 15 * 60

    with SessionLocal() as session:
        refresh = session.scalars(
            select(RefreshToken).where(RefreshToken.user_id == user_id)
        ).one()
        assert refresh.token_hash == sha256(body["refresh_token"].encode()).hexdigest()
        lifetime = refresh.expires_at - datetime.now(UTC)
        assert timedelta(days=30, seconds=-10) < lifetime <= timedelta(days=30)


def test_login_rejects_wrong_password_and_unknown_email_the_same_way(
    auth_client, account
):
    client, _ = auth_client
    _, email = account
    wrong_password = client.post(
        LOGIN_PATH, json={"email": email, "password": "Wrong password"}
    )
    unknown_email = client.post(
        LOGIN_PATH,
        json={"email": f"missing-{uuid4().hex}@example.com", "password": PASSWORD},
    )

    assert wrong_password.status_code == unknown_email.status_code == 401
    assert (
        wrong_password.json()
        == unknown_email.json()
        == {
            "code": "invalid_credentials",
            "message": "Неверная электронная почта или пароль",
            "details": [],
        }
    )
    with SessionLocal() as session:
        assert (
            session.scalar(
                select(RefreshToken).where(RefreshToken.user_id == account[0])
            )
            is None
        )


def test_login_returns_structured_validation_error_without_echoing_password(
    auth_client,
):
    client, _ = auth_client
    response = client.post(LOGIN_PATH, json={"email": "invalid", "password": PASSWORD})

    assert response.status_code == 422
    assert response.json()["code"] == "validation_error"
    assert response.json()["details"][0]["field"] == "email"
    assert PASSWORD not in response.text
