from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select

from db.connector import SessionLocal
from db.models import Debt, Notification, Repayment, ScheduledReminder, User

PATH = "/api/v1/debts"


def test_delete_removes_only_related_records(client, owner, portfolio):
    debt_id = portfolio["Вера"]
    other_id = portfolio["Георгий"]
    now = datetime.now(UTC)
    with SessionLocal.begin() as session:
        for current_id in (debt_id, other_id):
            debt = session.get(Debt, current_id)
            session.add_all(
                [
                    Repayment(
                        debt_id=current_id,
                        amount=debt.initial_amount - debt.remaining_amount,
                        repayment_date=now.date(),
                    ),
                    Notification(
                        user_id=owner,
                        debt_id=current_id,
                        event_type="repayment_recorded",
                        title="Записан возврат",
                        body="На карту",
                        dedup_key=f"repayment:{current_id}",
                    ),
                    ScheduledReminder(
                        debt_id=current_id,
                        trigger_type="on_due",
                        target_due_date=debt.due_date,
                        remind_at=now + timedelta(days=3),
                    ),
                ]
            )

    url = f"{PATH}/{debt_id}"
    response = client.delete(url)
    assert response.status_code == 204
    assert response.content == b""
    assert client.get(url).status_code == 404
    assert client.get(f"{url}/history").status_code == 404
    assert client.delete(url).status_code == 404
    assert client.get(f"{PATH}/{other_id}").status_code == 200

    with SessionLocal() as session:
        for model in (Repayment, Notification, ScheduledReminder):
            related = select(model.debt_id).where(
                model.debt_id.in_([debt_id, other_id])
            )
            assert session.scalars(related).all() == [other_id]


def test_delete_updates_summary_and_archive(client, portfolio):
    assert client.delete(f"{PATH}/{portfolio['Анна']}").status_code == 204
    assert client.delete(f"{PATH}/{portfolio['Елена']}").status_code == 204

    summary = client.get(f"{PATH}/summary", params={"direction": "i_owe"}).json()
    assert summary == {
        "direction": "i_owe",
        "total_remaining": "1200.00",
        "active_count": 3,
        "overdue_count": 0,
        "closed_count": 0,
    }
    assert client.get(PATH, params={"state": "closed"}).json() == {
        "total": 0,
        "items": [],
    }


def test_delete_rejects_foreign_and_missing_debts(client, portfolio):
    debt_id = portfolio["Чужой долг"]
    foreign = client.delete(f"{PATH}/{debt_id}")
    missing = client.delete(f"{PATH}/{2**63 - 1}")
    assert foreign.status_code == missing.status_code == 404
    assert foreign.json() == missing.json()
    assert foreign.json()["code"] == "debt_not_found"
    with SessionLocal() as session:
        assert session.get(Debt, debt_id) is not None


def test_delete_requires_account(client, owner, portfolio):
    url = f"{PATH}/{portfolio['Борис']}"
    token = client.headers.pop("Authorization")
    assert client.delete(url).status_code == 401
    client.headers["Authorization"] = token
    assert client.get(url).status_code == 200

    with SessionLocal.begin() as session:
        session.execute(delete(User).where(User.id == owner))
    assert client.delete(url).status_code == 401


def test_delete_validates_id(client, owner):
    for debt_id in ("abc", 0, -1, 2**63):
        response = client.delete(f"{PATH}/{debt_id}")
        assert response.status_code == 422
        assert response.json()["details"][0]["field"] == "debt_id"
