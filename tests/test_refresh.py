from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from secrets import token_urlsafe
from threading import Barrier
from uuid import uuid4

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select

from app.main import app
from db.connector import SessionLocal
from db.models import RefreshToken, User

REFRESH_PATH = "/api/v1/auth/refresh"
INVALID_REFRESH = {
    "code": "invalid_refresh_token",
    "message": "Сессия истекла или завершена. Войдите снова.",
    "details": [],
}


@pytest.fixture
def refresh_client(monkeypatch):
    signing_key = token_urlsafe(32)
    monkeypatch.setenv("JWT_SECRET", signing_key)
    with TestClient(app) as client:
        yield client, signing_key


@pytest.fixture
def registered_session(refresh_client):
    client, _ = refresh_client
    email = f"refresh-{uuid4().hex}@example.com"
    response = client.post(
        "/api/v1/auth/register",
        json={"name": "Тест", "email": email, "password": "DemoPassword42"},
    )
    assert response.status_code == 201
    yield response.json()

    with SessionLocal.begin() as session:
        session.execute(delete(User).where(User.email == email))


def test_refresh_replaces_the_token_and_keeps_the_same_user(
    refresh_client, registered_session
):
    client, signing_key = refresh_client
    previous = registered_session["refresh_token"]
    response = client.post(REFRESH_PATH, json={"refresh_token": previous})

    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    body = response.json()
    assert set(body) == {"access_token", "refresh_token", "token_type", "user"}
    assert body["user"] == registered_session["user"]
    assert body["access_token"] != registered_session["access_token"]
    assert body["refresh_token"] != previous
    assert body["token_type"] == "bearer"
    claims = jwt.decode(body["access_token"], signing_key, algorithms=["HS256"])
    assert claims["sub"] == str(body["user"]["id"])
    assert claims["exp"] - claims["iat"] == 15 * 60

    replay = client.post(REFRESH_PATH, json={"refresh_token": previous})
    assert replay.status_code == 401
    assert replay.json() == INVALID_REFRESH

    with SessionLocal() as session:
        records = session.scalars(
            select(RefreshToken).where(RefreshToken.user_id == body["user"]["id"])
        )
        by_hash = {record.token_hash: record for record in records}
        assert len(by_hash) == 2
        assert by_hash[sha256(previous.encode()).hexdigest()].revoked_at is not None
        replacement = by_hash[sha256(body["refresh_token"].encode()).hexdigest()]
        assert replacement.revoked_at is None
        assert (
            timedelta(days=30, seconds=-10)
            < replacement.expires_at - datetime.now(UTC)
            <= timedelta(days=30)
        )


def test_refresh_rejects_expired_and_unknown_tokens(refresh_client, registered_session):
    client, _ = refresh_client
    previous = registered_session["refresh_token"]
    user_id = registered_session["user"]["id"]
    with SessionLocal.begin() as session:
        token = session.scalars(
            select(RefreshToken).where(RefreshToken.user_id == user_id)
        ).one()
        token.expires_at = session.scalar(select(func.clock_timestamp())) - timedelta(
            seconds=1
        )

    for rejected_token in (previous, token_urlsafe(32)):
        response = client.post(REFRESH_PATH, json={"refresh_token": rejected_token})
        assert response.status_code == 401
        assert response.json() == INVALID_REFRESH

    with SessionLocal() as session:
        token = session.scalars(
            select(RefreshToken).where(RefreshToken.user_id == user_id)
        ).one()
        assert token.revoked_at is None


def test_refresh_validates_request_without_echoing_token(refresh_client):
    client, _ = refresh_client
    token = token_urlsafe(32)
    response = client.post(REFRESH_PATH, json={"refresh_token": [token]})

    assert response.status_code == 422
    assert response.json()["code"] == "validation_error"
    assert response.json()["details"][0]["field"] == "refresh_token"
    assert token not in response.text


def test_only_one_concurrent_refresh_succeeds(registered_session):
    previous = registered_session["refresh_token"]
    start = Barrier(2, timeout=5)

    def refresh():
        with TestClient(app) as client:
            start.wait()
            return client.post(REFRESH_PATH, json={"refresh_token": previous})

    with ThreadPoolExecutor(max_workers=2) as executor:
        requests = [executor.submit(refresh) for _ in range(2)]
        responses = [request.result(timeout=10) for request in requests]

    assert sorted(response.status_code for response in responses) == [200, 401]
    with SessionLocal() as session:
        records = session.scalars(
            select(RefreshToken).where(
                RefreshToken.user_id == registered_session["user"]["id"]
            )
        ).all()
        assert len(records) == 2
        assert sum(record.revoked_at is None for record in records) == 1
