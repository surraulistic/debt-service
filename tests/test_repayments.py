from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from threading import Barrier

import pytest

from db.connector import SessionLocal
from db.models import ScheduledReminder

PATH = "/api/v1/debts"
TODAY = date.today().isoformat()


@pytest.fixture
def debt(client, owner):
    response = client.post(
        PATH,
        json={
            "direction": "owed_to_me",
            "counterparty_name": "Иван",
            "amount": "100.50",
            "due_date": (date.today() + timedelta(days=5)).isoformat(),
        },
    )
    assert response.status_code == 201
    return response.json()


def test_partial_and_full_repayment(client, debt):
    url = f"{PATH}/{debt['id']}"
    with SessionLocal.begin() as session:
        reminder = ScheduledReminder(
            debt_id=debt["id"],
            trigger_type="on_due",
            target_due_date=date.fromisoformat(debt["due_date"]),
            remind_at=datetime.now(UTC) + timedelta(days=5),
        )
        session.add(reminder)
        session.flush()
        reminder_id = reminder.id

    response = client.post(
        f"{url}/repayments",
        json={"amount": 30.51, "repayment_date": TODAY, "note": "  На карту  "},
    )
    assert response.status_code == 201
    partial = response.json()
    assert partial["repayment"] == {
        "id": partial["repayment"]["id"],
        "debt_id": debt["id"],
        "amount": "30.51",
        "note": "На карту",
        "repayment_date": TODAY,
        "created_at": partial["debt"]["updated_at"],
    }
    assert partial["debt"]["remaining_amount"] == "69.99"
    assert partial["debt"]["repaid_amount"] == "30.51"
    assert partial["debt"]["status"] == "active"
    assert partial["debt"]["closed_at"] is None
    assert client.get(url).json() == partial["debt"]
    with SessionLocal() as session:
        assert session.get(ScheduledReminder, reminder_id).status == "pending"

    response = client.post(
        f"{url}/repayments",
        json={"mode": "full", "amount": "100.50", "repayment_date": TODAY},
    )
    assert response.status_code == 201
    result = response.json()
    assert result["repayment"]["amount"] == "69.99"
    closed = result["debt"]
    assert closed["status"] == "closed"
    assert closed["remaining_amount"] == "0.00"
    assert closed["repaid_amount"] == closed["initial_amount"] == "100.50"
    assert (
        closed["closed_at"] == closed["updated_at"] == result["repayment"]["created_at"]
    )
    assert client.get(PATH, params={"state": "closed"}).json()["items"] == [closed]
    summary = client.get(f"{PATH}/summary", params={"direction": "owed_to_me"}).json()
    assert summary["total_remaining"] == "0.00"
    assert summary["closed_count"] == 1
    assert summary["active_count"] == 0
    with SessionLocal() as session:
        assert session.get(ScheduledReminder, reminder_id).status == "cancelled"

    repeat = client.post(
        f"{url}/repayments", json={"mode": "full", "repayment_date": TODAY}
    )
    assert repeat.status_code == 409
    assert repeat.json()["code"] == "debt_already_closed"
    items = client.get(f"{url}/history").json()["items"]
    assert [item["amount"] for item in items] == ["69.99", "30.51", "100.50"]
    assert items[1]["note"] == "На карту"

    feed = client.get("/api/v1/notifications").json()
    assert feed["unread_count"] == 2
    latest, first = feed["items"]
    for event in (latest, first):
        assert event["event_type"] == "repayment_recorded"
        assert event["debt_id"] == debt["id"]
        assert debt["counterparty_name"] in event["title"]
    assert "30,51 ₽" in first["body"] and "69,99 ₽" in first["body"]
    assert "69,99 ₽" in latest["body"] and "Долг закрыт" in latest["body"]


def test_last_kopeck_requires_full_repayment(client, portfolio):
    url = f"{PATH}/{portfolio['Анна']}/repayments"
    partial = client.post(url, json={"amount": "199.99", "repayment_date": TODAY})
    assert partial.json()["debt"]["status"] == "overdue"
    rejected = client.post(url, json={"amount": "0.01", "repayment_date": TODAY})
    assert rejected.status_code == 400
    result = client.post(url, json={"mode": "full", "repayment_date": TODAY})
    assert result.json()["repayment"]["amount"] == "0.01"
    body = result.json()["debt"]
    assert body["status"] == "closed"
    assert body["overdue_days"] == 0
    assert body["repaid_amount"] == "600.00"


def test_invalid_amount_does_not_change_balance_or_history(client, debt):
    url = f"{PATH}/{debt['id']}"
    original = client.get(f"{url}/history").json()
    for amount in (None, "0", -1, "100.50", "100.51"):
        response = client.post(
            f"{url}/repayments", json={"amount": amount, "repayment_date": TODAY}
        )
        assert response.status_code == 400
        assert response.json()["code"] == "invalid_repayment_amount"
    assert client.get(url).json() == debt
    assert client.get(f"{url}/history").json() == original


def test_repayment_validates_input(client, debt):
    url = f"{PATH}/{debt['id']}/repayments"
    for payload in [
        {"mode": "full"},
        {"repayment_date": "2026-02-29", "amount": 5},
        {"repayment_date": 0, "amount": 5},
        {"repayment_date": TODAY, "amount": "0.001"},
        {"repayment_date": TODAY, "mode": "other"},
        {"repayment_date": TODAY, "mode": "full", "user_id": 1},
        {"repayment_date": TODAY, "amount": 5, "note": "a\x00b"},
    ]:
        response = client.post(url, json=payload)
        assert response.status_code == 422
        assert response.json()["code"] == "validation_error"


def test_repayment_requires_owner(client, portfolio):
    payload = {"mode": "full", "repayment_date": TODAY}
    foreign = client.post(f"{PATH}/{portfolio['Чужой долг']}/repayments", json=payload)
    missing = client.post(f"{PATH}/{2**63 - 1}/repayments", json=payload)
    assert foreign.status_code == missing.status_code == 404
    assert foreign.json() == missing.json()
    assert foreign.json()["code"] == "debt_not_found"
    del client.headers["Authorization"]
    response = client.post(f"{PATH}/{portfolio['Анна']}/repayments", json=payload)
    assert response.status_code == 401


@pytest.mark.parametrize(
    "payload, statuses, remaining, amounts",
    [
        ({"amount": "25.25"}, [201, 201], "50.00", ["25.25", "25.25"]),
        ({"amount": "50.25"}, [201, 400], "50.25", ["50.25"]),
        ({"amount": "80.00"}, [201, 400], "20.50", ["80.00"]),
        ({"mode": "full"}, [201, 409], "0.00", ["100.50"]),
    ],
)
def test_concurrent_repayments(client, debt, payload, statuses, remaining, amounts):
    url = f"{PATH}/{debt['id']}"
    start = Barrier(2, timeout=5)

    def repay():
        start.wait()
        return client.post(
            f"{url}/repayments", json={**payload, "repayment_date": TODAY}
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        requests = [pool.submit(repay) for _ in range(2)]
        assert sorted(req.result().status_code for req in requests) == statuses

    assert client.get("/api/v1/notifications").json()["unread_count"] == len(amounts)
    assert client.get(url).json()["remaining_amount"] == remaining
    items = client.get(f"{url}/history").json()["items"]
    assert [item["amount"] for item in items if item["kind"] == "repayment"] == amounts
