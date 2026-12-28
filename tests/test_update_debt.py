from datetime import UTC, datetime

from sqlalchemy import select

from db.connector import SessionLocal
from db.models import Debt, ScheduledReminder

PATH = "/api/v1/debts"


def test_patch_preserves_omitted_fields(client, portfolio):
    url = f"{PATH}/{portfolio['Борис']}"
    original = client.get(url).json()
    response = client.patch(url, json={"counterparty_name": "  Иван  "})
    assert response.status_code == 200
    updated = response.json()
    assert updated["updated_at"] > original["updated_at"]
    assert updated == {
        **original,
        "counterparty_name": "Иван",
        "updated_at": updated["updated_at"],
    }
    assert client.get(url).json() == updated
    assert client.patch(url, json={}).json() == updated


def test_due_date_starts_on_owner_local_opening_day(client, portfolio):
    debt_id = portfolio["Анна"]
    url = f"{PATH}/{debt_id}"
    with SessionLocal.begin() as session:
        debt = session.get(Debt, debt_id)
        debt.created_at = datetime(2025, 1, 1, 10, tzinfo=UTC)

    original = client.get(url).json()
    response = client.patch(url, json={"due_date": "2025-01-01", "comment": "Изменение"})
    assert response.status_code == 422
    assert response.json()["code"] == "validation_error"
    assert response.json()["details"][0]["field"] == "due_date"
    assert client.get(url).json() == original

    response = client.patch(url, json={"due_date": "2025-01-02"})
    assert response.status_code == 200
    assert response.json()["status"] == "overdue"


def test_set_and_clear_due_date(client, portfolio):
    url = f"{PATH}/{portfolio['Дарья']}"
    yesterday = client.get(f"{PATH}/{portfolio['Анна']}").json()["due_date"]
    fields = {
        "direction": "owed_to_me",
        "due_date": yesterday,
        "comment": "Билеты",
        "remind_enabled": True,
        "remind_days_before": [3, 1, 0],
        "remind_time": "08:05",
    }
    response = client.patch(url, json=fields)
    assert response.status_code == 200
    updated = response.json()
    assert all(updated[key] == value for key, value in fields.items())
    assert updated["status"] == "overdue"
    assert updated["overdue_days"] == 1

    cleared = client.patch(url, json={"due_date": None, "comment": None}).json()
    assert cleared["due_date"] is None
    assert cleared["comment"] is None
    assert cleared["status"] == "active"
    assert cleared["overdue_days"] == 0
    assert cleared["remind_time"] == "08:05"
    assert client.get(url).json() == cleared


def test_edit_amount_preserves_repaid_and_closes_at_zero_balance(client, portfolio):
    url = f"{PATH}/{portfolio['Анна']}"
    for amount, balance in [(700.25, "300.25"), ("400.01", "0.01")]:
        response = client.patch(url, json={"initial_amount": amount})
        assert response.status_code == 200
        body = response.json()
        assert body["initial_amount"] == str(amount)
        assert body["repaid_amount"] == "400.00"
        assert body["remaining_amount"] == balance
        assert body["status"] == "overdue"
        assert body["closed_at"] is None

    closed = client.patch(url, json={"initial_amount": "400.00"}).json()
    assert closed["remaining_amount"] == "0.00"
    assert closed["repaid_amount"] == closed["initial_amount"] == "400.00"
    assert closed["status"] == "closed"
    assert closed["overdue_days"] == 0
    assert closed["closed_at"] == closed["updated_at"]

    response = client.patch(url, json={"initial_amount": 500})
    assert response.status_code == 409
    assert response.json()["code"] == "debt_closed"
    assert client.get(url).json() == closed


def test_invalid_amount_rejects_whole_patch(client, portfolio):
    url = f"{PATH}/{portfolio['Анна']}"
    original = client.get(url).json()
    for amount in ("399.99", 0, -1):
        response = client.patch(url, json={"initial_amount": amount, "due_date": None})
        assert response.status_code == 400
        assert response.json()["code"] == "invalid_amount"
        assert client.get(url).json() == original


def test_patch_requires_owner(client, portfolio):
    payload = {"comment": "Запись"}
    foreign = client.patch(f"{PATH}/{portfolio['Чужой долг']}", json=payload)
    missing = client.patch(f"{PATH}/{2**63 - 1}", json=payload)
    assert foreign.status_code == missing.status_code == 404
    assert foreign.json() == missing.json()
    assert foreign.json()["code"] == "debt_not_found"

    del client.headers["Authorization"]
    response = client.patch(f"{PATH}/{portfolio['Анна']}", json=payload)
    assert response.status_code == 401
    assert response.json()["code"] == "unauthorized"


def test_patch_validates_fields(client, portfolio):
    url = f"{PATH}/{portfolio['Анна']}"
    for field, value in [
        ("counterparty_name", None),
        ("counterparty_name", "  "),
        ("direction", None),
        ("initial_amount", None),
        ("initial_amount", "700.001"),
        ("initial_amount", "10000000000"),
        ("due_date", "2026-02-30"),
        ("remind_days_before", [True]),
        ("remind_time", "24:00"),
        ("user_id", 42),
        ("remaining_amount", 1),
        ("status", "closed"),
        ("amount", 1000),
    ]:
        response = client.patch(url, json={field: value})
        assert response.status_code == 422, field
        assert response.json()["details"][0]["field"] == field


def test_schedule_change_only_cancels_pending_reminders(client, portfolio):
    debt_id = portfolio["Борис"]
    url = f"{PATH}/{debt_id}"
    with SessionLocal.begin() as session:
        due_date = session.get(Debt, debt_id).due_date
        for trigger, status in [("on_due", "sent"), ("overdue_first_day", "pending")]:
            session.add(
                ScheduledReminder(
                    debt_id=debt_id,
                    trigger_type=trigger,
                    target_due_date=due_date,
                    remind_at=datetime.now(UTC),
                    status=status,
                )
            )

    def statuses():
        with SessionLocal() as session:
            return dict(
                session.execute(
                    select(
                        ScheduledReminder.trigger_type, ScheduledReminder.status
                    ).where(ScheduledReminder.debt_id == debt_id)
                ).all()
            )

    assert client.patch(url, json={"comment": "Кино"}).status_code == 200
    assert statuses() == {"on_due": "sent", "overdue_first_day": "pending"}
    assert client.patch(url, json={"due_date": None}).status_code == 200
    assert statuses() == {"on_due": "sent", "overdue_first_day": "cancelled"}
