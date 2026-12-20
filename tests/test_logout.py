from datetime import UTC, datetime, timedelta
from hashlib import sha256
from secrets import token_urlsafe
from uuid import uuid4

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.main import app
from db.connector import SessionLocal
from db.models import RefreshToken, User

LOGOUT_PATH = "/api/v1/auth/logout"
REFRESH_PATH = "/api/v1/auth/refresh"
PASSWORD = "DemoPassword42"
DEBT_PAYLOAD = {"direction": "i_owe", "counterparty_name": "Тест", "amount": "100.00"}


@pytest.fixture
def logout_client(monkeypatch):
    secret = token_urlsafe(32)
    monkeypatch.setenv("JWT_SECRET", secret)
    with TestClient(app) as client:
        yield client, secret


@pytest.fixture
def register(logout_client):
    client, _ = logout_client
    emails = []

    def create_account():
        email = f"logout-{uuid4().hex}@example.com"
        emails.append(email)
        response = client.post(
            "/api/v1/auth/register",
            json={"name": "Тест", "email": email, "password": PASSWORD},
        )
        assert response.status_code == 201
        return response.json()

    yield create_account

    with SessionLocal.begin() as session:
        session.execute(delete(User).where(User.email.in_(emails)))


def test_logout_revokes_only_the_given_session(logout_client, register):
    client, _ = logout_client
    account = register()
    another_login = client.post(
        "/api/v1/auth/login",
        json={"email": account["user"]["email"], "password": PASSWORD},
    )
    assert another_login.status_code == 200
    another_session = another_login.json()
    payload = {"refresh_token": account["refresh_token"]}
    headers = {"Authorization": f"Bearer {account['access_token']}"}

    response = client.post(LOGOUT_PATH, json=payload, headers=headers)
    assert response.status_code == 204
    assert response.content == b""
    assert client.post(LOGOUT_PATH, json=payload, headers=headers).status_code == 401
    assert (
        client.post("/api/v1/debts", json=DEBT_PAYLOAD, headers=headers).status_code
        == 401
    )
    assert (
        client.post(
            "/api/v1/debts",
            json=DEBT_PAYLOAD,
            headers={"Authorization": f"Bearer {another_session['access_token']}"},
        ).status_code
        == 201
    )

    with SessionLocal() as session:
        token = session.scalars(
            select(RefreshToken).where(
                RefreshToken.token_hash
                == sha256(account["refresh_token"].encode()).hexdigest()
            )
        ).one()
        assert token.revoked_at is not None

    assert client.post(REFRESH_PATH, json=payload).status_code == 401
    assert (
        client.post(
            REFRESH_PATH, json={"refresh_token": another_session["refresh_token"]}
        ).status_code
        == 200
    )


def test_logout_requires_a_valid_access_token(logout_client, register):
    client, secret = logout_client
    account = register()
    now = datetime.now(UTC)
    claims = jwt.decode(account["access_token"], secret, algorithms=["HS256"])
    expired = jwt.encode(
        {
            "sub": str(account["user"]["id"]),
            "sid": claims["sid"],
            "iat": now - timedelta(minutes=16),
            "exp": now - timedelta(minutes=1),
        },
        secret,
        algorithm="HS256",
    )
    payload = {"refresh_token": account["refresh_token"]}
    credentials = (
        {},
        {"Authorization": "Bearer invalid"},
        {"Authorization": f"Bearer {expired}"},
    )

    for headers in credentials:
        response = client.post(LOGOUT_PATH, json=payload, headers=headers)
        assert response.status_code == 401
        assert response.json()["code"] == "unauthorized"
        assert response.headers["WWW-Authenticate"] == "Bearer"

    assert client.post(REFRESH_PATH, json=payload).status_code == 200


def test_refresh_invalidates_only_previous_access_token(logout_client, register):
    client, _ = logout_client
    account = register()
    refreshed = client.post(
        REFRESH_PATH, json={"refresh_token": account["refresh_token"]}
    )
    assert refreshed.status_code == 200
    for access_token, expected in (
        (account["access_token"], 401),
        (refreshed.json()["access_token"], 201),
    ):
        result = client.post(
            "/api/v1/debts",
            json=DEBT_PAYLOAD,
            headers={"Authorization": f"Bearer {access_token}"},
        )
        assert result.status_code == expected


def test_logout_does_not_revoke_another_users_token(logout_client, register):
    client, _ = logout_client
    account = register()
    another_account = register()
    response = client.post(
        LOGOUT_PATH,
        json={"refresh_token": another_account["refresh_token"]},
        headers={"Authorization": f"Bearer {account['access_token']}"},
    )

    assert response.status_code == 401
    for user in (account, another_account):
        assert (
            client.post(
                REFRESH_PATH, json={"refresh_token": user["refresh_token"]}
            ).status_code
            == 200
        )


def test_logout_requires_a_refresh_token_in_the_body(logout_client, register):
    client, _ = logout_client
    account = register()
    response = client.post(
        LOGOUT_PATH,
        json={},
        headers={"Authorization": f"Bearer {account['access_token']}"},
    )

    assert response.status_code == 422
    assert response.json()["code"] == "validation_error"
    assert response.json()["details"][0]["field"] == "refresh_token"
