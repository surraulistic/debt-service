from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.main import app
from db.connector import SessionLocal
from db.models import RefreshToken, User

CHANGE_PATH = "/api/v1/auth/password/change"
LOGIN_PATH = "/api/v1/auth/login"
REFRESH_PATH = "/api/v1/auth/refresh"
PASSWORD = "DemoPassword42"
NEW_PASSWORD = "ChangedPassword43"


def authorization(tokens):
    return {"Authorization": f"Bearer {tokens['access_token']}"}


@pytest.fixture
def account_factory(client):
    emails = []

    def create_account():
        email = f"change-{uuid4().hex}@example.com"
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


def change(client, account, **passwords):
    payload = {"current_password": PASSWORD, "new_password": NEW_PASSWORD} | passwords
    return client.post(CHANGE_PATH, json=payload, headers=authorization(account))


def login(client, account, password=PASSWORD):
    return client.post(
        LOGIN_PATH, json={"email": account["user"]["email"], "password": password}
    )


def refresh(client, tokens):
    return client.post(REFRESH_PATH, json={"refresh_token": tokens["refresh_token"]})


def test_change_password_revokes_all_sessions_and_requires_new_login(client, account_factory):
    account = account_factory()
    other_session = login(client, account).json()
    another_user = account_factory()
    with SessionLocal() as session:
        previous_hash = session.get(User, account["user"]["id"]).password_hash

    response = change(client, account)
    assert response.status_code == 200
    assert response.json() == {"message": "Пароль изменен"}
    for tokens in (account, other_session):
        assert client.get("/api/v1/me", headers=authorization(tokens)).status_code == 401
        assert refresh(client, tokens).status_code == 401
    assert client.get("/api/v1/me", headers=authorization(another_user)).status_code == 200

    assert login(client, account).status_code == 401
    assert login(client, account, NEW_PASSWORD).status_code == 200
    with SessionLocal() as session:
        user = session.get(User, account["user"]["id"])
        assert user.password_hash != previous_hash
        assert NEW_PASSWORD not in user.password_hash


def test_wrong_current_password_leaves_password_and_sessions_valid(client, account_factory):
    account = account_factory()
    response = change(client, account, current_password="IncorrectPassword99")
    assert response.status_code == 400
    assert response.json()["code"] == "invalid_current_password"
    assert client.get("/api/v1/me", headers=authorization(account)).status_code == 200
    assert login(client, account).status_code == 200
    assert login(client, account, NEW_PASSWORD).status_code == 401


@pytest.mark.parametrize("new_password", ["short42", "123456789", "LettersOnly", PASSWORD])
def test_invalid_new_password_does_not_change_account(client, account_factory, new_password):
    account = account_factory()
    response = change(client, account, new_password=new_password)
    assert response.status_code == 422
    assert response.json()["code"] == "validation_error"
    assert response.json()["details"][0]["field"] == "new_password"
    assert new_password not in response.text
    assert client.get("/api/v1/me", headers=authorization(account)).status_code == 200


def test_change_password_requires_active_session(client, account_factory):
    account = account_factory()
    payload = {"current_password": PASSWORD, "new_password": NEW_PASSWORD}
    assert client.post(CHANGE_PATH, json=payload).status_code == 401
    assert refresh(client, account).status_code == 200
    assert change(client, account).status_code == 401


@pytest.mark.parametrize("action", ["login", "refresh"])
def test_password_change_cannot_leave_concurrent_old_session_active(client, account_factory, action):
    account = account_factory()
    another_session = login(client, account).json()
    barrier = Barrier(2, timeout=5)

    def password_change():
        with TestClient(app) as worker:
            barrier.wait()
            return change(worker, account)

    def competing_request():
        with TestClient(app) as worker:
            barrier.wait()
            if action == "login":
                return login(worker, account)
            return refresh(worker, another_session)

    with ThreadPoolExecutor(max_workers=2) as executor:
        change_future = executor.submit(password_change)
        request_future = executor.submit(competing_request)
        changed = change_future.result(timeout=15)
        concurrent = request_future.result(timeout=15)

    assert changed.status_code == 200
    assert concurrent.status_code in (200, 401)
    if concurrent.status_code == 200:
        assert refresh(client, concurrent.json()).status_code == 401
        assert client.get("/api/v1/me", headers=authorization(concurrent.json())).status_code == 401
    with SessionLocal() as session:
        active = session.scalars(
            select(RefreshToken).where(
                RefreshToken.user_id == account["user"]["id"],
                RefreshToken.revoked_at.is_(None),
            )
        ).all()
        assert active == []


def test_only_one_concurrent_password_change_succeeds(client, account_factory):
    account = account_factory()
    barrier = Barrier(2, timeout=5)

    def password_change():
        with TestClient(app) as worker:
            barrier.wait()
            return change(worker, account)

    with ThreadPoolExecutor(max_workers=2) as executor:
        requests = [executor.submit(password_change) for _ in range(2)]
        responses = [request.result(timeout=15) for request in requests]

    assert sorted(response.status_code for response in responses) == [200, 401]
