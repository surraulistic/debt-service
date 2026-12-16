from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from db.connector import SessionLocal
from db.models import Debt, Notification, Repayment

PATH = "/api/v1/debts"
ZONE = ZoneInfo("Pacific/Kiritimati")


def history(client, debt_id):
    response = client.get(f"{PATH}/{debt_id}/history")
    assert response.status_code == 200
    return response.json()["items"]


def test_history_orders_events_by_recording_time(client, owner, portfolio):
    debt_id = portfolio["Анна"]
    with SessionLocal.begin() as session:
        debt = session.get(Debt, debt_id)
        debt.created_at = datetime(2026, 1, 1, 12, tzinfo=UTC)
        debt.due_date = date(2026, 1, 4)
        debt.comment = "Билеты"
        repayment = Repayment(
            debt_id=debt_id,
            amount=400,
            repayment_date=date(2026, 1, 3),
            created_at=datetime(2026, 1, 6, 8, tzinfo=UTC),
            note="На карту",
        )
        session.add(repayment)
        for kind, day in [
            ("reminder_due", 3),
            ("overdue", 4),
            ("repayment_recorded", 6),
        ]:
            session.add(
                Notification(
                    user_id=owner,
                    debt_id=debt_id,
                    event_type=kind,
                    title="Событие",
                    body="Уведомление",
                    dedup_key=kind,
                    created_at=datetime(2026, 1, day, 13, tzinfo=UTC),
                )
            )
        session.flush()
        repayment_id = repayment.id

    items = history(client, debt_id)
    assert [item["kind"] for item in items] == [
        "repayment",
        "overdue",
        "reminder_sent",
        "debt_created",
    ]
    assert items[0] == {
        "id": f"rep_{repayment_id}",
        "kind": "repayment",
        "title": "Записан возврат",
        "amount": "400.00",
        "note": "На карту",
        "event_date": "2026-01-03",
        "created_at": "2026-01-06T08:00:00Z",
    }
    assert items[1]["event_date"] == "2026-01-05"
    assert items[1]["amount"] is None
    assert items[2]["event_date"] == "2026-01-04"
    assert items[3] == {
        "id": f"created_{debt_id}",
        "kind": "debt_created",
        "title": "Долг создан",
        "amount": "600.00",
        "note": "Билеты",
        "event_date": "2026-01-02",
        "created_at": "2026-01-01T12:00:00Z",
    }


def test_overdue_starts_at_local_midnight_without_notification(client, portfolio):
    debt_id = portfolio["Анна"]
    with SessionLocal.begin() as session:
        debt = session.get(Debt, debt_id)
        debt.remind_enabled = False
        first_day = debt.due_date + timedelta(days=1)

    overdue, created = history(client, debt_id)
    assert overdue["kind"] == "overdue"
    assert overdue["event_date"] == first_day.isoformat()
    assert datetime.fromisoformat(overdue["created_at"]) == datetime.combine(
        first_day, time.min, tzinfo=ZONE
    )
    assert created["kind"] == "debt_created"

    for name in ("Борис", "Вера", "Дарья"):
        assert [item["kind"] for item in history(client, portfolio[name])] == [
            "debt_created"
        ]


def test_closed_debt_keeps_returns_and_stable_order(client, portfolio):
    debt_id = portfolio["Елена"]
    with SessionLocal.begin() as session:
        debt = session.get(Debt, debt_id)
        debt.due_date = debt.closed_at.astimezone(ZONE).date()
        for amount in (100, 500):
            session.add(
                Repayment(
                    debt_id=debt_id,
                    amount=amount,
                    repayment_date=debt.due_date,
                    created_at=debt.closed_at,
                )
            )

    items = history(client, debt_id)
    assert [item["amount"] for item in items] == ["500.00", "100.00", "600.00"]
    assert len({item["id"] for item in items}) == 3
    assert history(client, debt_id) == items


def test_history_is_only_available_to_owner(client, portfolio):
    foreign = client.get(f"{PATH}/{portfolio['Чужой долг']}/history")
    missing = client.get(f"{PATH}/{2**63 - 1}/history")
    assert foreign.status_code == missing.status_code == 404
    assert foreign.json() == missing.json()
    assert foreign.json()["code"] == "debt_not_found"

    for debt_id in (0, "abc", 2**63):
        response = client.get(f"{PATH}/{debt_id}/history")
        assert response.status_code == 422
        assert response.json()["details"][0]["field"] == "debt_id"


def test_history_requires_account(client):
    response = client.get(f"{PATH}/1/history")
    assert response.status_code == 401
    assert response.json()["code"] == "unauthorized"
