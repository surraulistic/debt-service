from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier

import pytest
from fastapi.testclient import TestClient

from app.main import app
from db.connector import SessionLocal
from db.models import Debt, Notification

PATH = "/api/v1/notifications"
CREATED_AT = datetime(2026, 1, 10, 12, tzinfo=UTC)


@pytest.fixture
def notifications(owner, portfolio):
    with SessionLocal.begin() as session:
        foreign_debt = session.get(Debt, portfolio["Чужой долг"])
        rows = [
            Notification(
                user_id=owner,
                debt_id=portfolio["Анна"],
                event_type="reminder_before",
                title="Напоминание",
                body="Скоро срок возврата",
                dedup_key="first",
                created_at=CREATED_AT - timedelta(days=1),
            ),
            Notification(
                user_id=owner,
                debt_id=portfolio["Анна"],
                event_type="reminder_due",
                title="Срок возврата",
                body="Пора вернуть долг",
                dedup_key="second",
                created_at=CREATED_AT,
            ),
            Notification(
                user_id=owner,
                debt_id=portfolio["Борис"],
                event_type="repayment_recorded",
                title="Возврат",
                body="Записан возврат",
                is_read=True,
                read_at=CREATED_AT,
                dedup_key="third",
                created_at=CREATED_AT,
            ),
            Notification(
                user_id=foreign_debt.user_id,
                debt_id=foreign_debt.id,
                event_type="overdue",
                title="Чужое уведомление",
                body="Чужой долг",
                dedup_key="foreign",
                created_at=CREATED_AT + timedelta(days=1),
            ),
        ]
        session.add_all(rows)
        session.flush()
        return [row.id for row in rows]


def test_empty_feed(client, owner):
    response = client.get(PATH)
    assert response.status_code == 200
    assert response.json() == {"unread_count": 0, "items": []}

    response = client.patch(f"{PATH}/read", json={"mark_all": True})
    assert response.status_code == 200
    assert response.json() == {"updated_count": 0, "unread_count": 0}


def test_feed_filters_and_pagination(client, notifications, portfolio):
    first, second, already_read, _ = notifications

    response = client.get(PATH)
    assert response.status_code == 200
    feed = response.json()
    assert feed["unread_count"] == 2
    assert [item["id"] for item in feed["items"]] == [already_read, second, first]
    assert feed["items"][1] == {
        "id": second,
        "debt_id": portfolio["Анна"],
        "event_type": "reminder_due",
        "title": "Срок возврата",
        "body": "Пора вернуть долг",
        "is_read": False,
        "read_at": None,
        "created_at": "2026-01-10T12:00:00Z",
    }

    response = client.get(PATH, params={"unread_only": True, "limit": 1})
    assert response.status_code == 200
    assert response.json()["unread_count"] == 2
    assert [item["id"] for item in response.json()["items"]] == [second]

    response = client.get(PATH, params={"unread_only": True, "limit": 1, "offset": 1})
    assert response.status_code == 200
    assert [item["id"] for item in response.json()["items"]] == [first]

    response = client.get(PATH, params={"offset": 100})
    assert response.status_code == 200
    assert response.json() == {"unread_count": 2, "items": []}


def test_mark_selected_and_all_are_scoped_and_idempotent(client, notifications):
    first, second, already_read, foreign = notifications
    selection = {"notification_ids": [first, first, already_read, foreign, 2**63 - 1]}

    result = client.patch(f"{PATH}/read", json=selection)
    assert result.status_code == 200
    assert result.json() == {"updated_count": 1, "unread_count": 1}

    with SessionLocal() as session:
        first_read_at = session.get(Notification, first).read_at
        assert first_read_at is not None
        assert session.get(Notification, already_read).read_at == CREATED_AT

    result = client.patch(f"{PATH}/read", json=selection)
    assert result.status_code == 200
    assert result.json() == {"updated_count": 0, "unread_count": 1}

    result = client.patch(f"{PATH}/read", json={})
    assert result.status_code == 200
    assert result.json() == {"updated_count": 0, "unread_count": 1}

    result = client.patch(f"{PATH}/read", json={"mark_all": True})
    assert result.status_code == 200
    assert result.json() == {"updated_count": 1, "unread_count": 0}

    result = client.patch(f"{PATH}/read", json={"mark_all": True})
    assert result.status_code == 200
    assert result.json() == {"updated_count": 0, "unread_count": 0}

    assert client.get(PATH, params={"unread_only": True}).json() == {
        "unread_count": 0,
        "items": [],
    }
    with SessionLocal() as session:
        assert session.get(Notification, first).read_at == first_read_at
        assert session.get(Notification, second).is_read
        assert session.get(Notification, already_read).read_at == CREATED_AT
        assert not session.get(Notification, foreign).is_read
        assert session.get(Notification, foreign).read_at is None


def test_concurrent_mark_requests_count_one_update(client, notifications):
    first = notifications[0]
    headers = dict(client.headers)
    barrier = Barrier(2, timeout=5)

    def mark_read():
        with TestClient(app, headers=headers) as request_client:
            barrier.wait()
            response = request_client.patch(
                f"{PATH}/read", json={"notification_ids": [first]}
            )
            assert response.status_code == 200
            return response.json()

    with ThreadPoolExecutor(max_workers=2) as executor:
        first_request = executor.submit(mark_read)
        second_request = executor.submit(mark_read)
        results = [first_request.result(), second_request.result()]
    assert sorted(result["updated_count"] for result in results) == [0, 1]
    assert all(result["unread_count"] == 1 for result in results)


@pytest.mark.parametrize(
    "params",
    [
        {"limit": 0},
        {"limit": 101},
        {"offset": -1},
        {"offset": 2**63},
        {"unread_only": "unknown"},
    ],
)
def test_feed_validation(client, owner, params):
    response = client.get(PATH, params=params)
    assert response.status_code == 422
    assert response.json()["code"] == "validation_error"


@pytest.mark.parametrize(
    "body",
    [
        {"notification_ids": [0]},
        {"notification_ids": [2**63]},
        {"notification_ids": [True]},
        {"notification_ids": ["1"]},
        {"notification_ids": None},
        {"mark_all": 1},
    ],
)
def test_mark_read_validation(client, owner, body):
    response = client.patch(f"{PATH}/read", json=body)
    assert response.status_code == 422
    assert response.json()["code"] == "validation_error"


def test_notifications_require_authentication(client):
    assert client.get(PATH).status_code == 401
    assert client.patch(f"{PATH}/read", json={"mark_all": True}).status_code == 401
