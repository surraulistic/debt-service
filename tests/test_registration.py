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
from db.models import RefreshToken, User, UserSettings

REGISTER_PATH = "/api/v1/auth/register"
PASSWORD = "DemoPassword42"


@pytest.fixture
def registration_client(monkeypatch):
    secret = token_urlsafe(32)
    monkeypatch.setenv("JWT_SECRET", secret)
    with TestClient(app) as client:
        yield client, secret


@pytest.fixture
def registration_email():
    email = f"registration-{uuid4().hex}@example.com"
    yield email
    with SessionLocal.begin() as session:
        session.execute(delete(User).where(User.email == email))


def test_registration_creates_account_settings_and_session(
    registration_client, registration_email
):
    client, secret = registration_client
    response = client.post(
        REGISTER_PATH,
        json={
            "name": "  Алексей  ",
            "email": registration_email.upper(),
            "password": PASSWORD,
        },
    )

    assert response.status_code == 201
    body = response.json()
    assert set(body) == {"access_token", "refresh_token", "token_type", "user"}
    assert body["token_type"] == "bearer"
    user = body["user"]
    assert set(user) == {"id", "name", "email", "created_at"}
    assert user["name"] == "Алексей"
    assert user["email"] == registration_email
    assert user["created_at"].endswith("Z")

    claims = jwt.decode(body["access_token"], secret, algorithms=["HS256"])
    assert claims["sub"] == str(user["id"])
    assert claims["exp"] - claims["iat"] == 15 * 60

    with SessionLocal() as session:
        account = session.get(User, user["id"])
        assert account is not None
        assert account.password_hash.startswith("$argon2id$")
        assert PasswordHasher().verify(account.password_hash, PASSWORD)
        settings = session.get(UserSettings, user["id"])
        assert settings is not None
        assert settings.theme == "system"
        refresh = session.scalars(
            select(RefreshToken).where(RefreshToken.user_id == user["id"])
        ).one()
        assert refresh.token_hash == sha256(body["refresh_token"].encode()).hexdigest()
        delta = refresh.expires_at - datetime.now(UTC)
        assert timedelta(days=30, seconds=-10) < delta <= timedelta(days=30)


def test_registration_returns_conflict_for_existing_email(
    registration_client, registration_email
):
    client, _ = registration_client
    payload = {"name": "Алексей", "email": registration_email, "password": PASSWORD}
    assert client.post(REGISTER_PATH, json=payload).status_code == 201

    response = client.post(
        REGISTER_PATH, json={**payload, "email": registration_email.upper()}
    )

    assert response.status_code == 409
    assert response.json()["code"] == "email_already_exists"


def test_registration_validation_does_not_echo_password(registration_client):
    client, _ = registration_client
    password = "unpublishedpassword"
    response = client.post(
        REGISTER_PATH, json={"name": "  ", "email": "invalid", "password": password}
    )

    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "validation_error"
    assert {detail["field"] for detail in body["details"]} == {
        "name",
        "email",
        "password",
    }
    assert password not in response.text


def test_registration_without_signing_key_does_not_create_user(
    monkeypatch, registration_email
):
    monkeypatch.setenv("JWT_SECRET", "")
    with TestClient(app) as client:
        response = client.post(
            REGISTER_PATH,
            json={"name": "Алексей", "email": registration_email, "password": PASSWORD},
        )

    assert response.status_code == 500
    assert response.json()["code"] == "auth_unavailable"
    with SessionLocal() as session:
        assert (
            session.scalar(select(User).where(User.email == registration_email)) is None
        )
