from datetime import UTC, datetime
from decimal import Decimal

from db.connector import SessionLocal
from db.models import Debt

PATH = "/api/v1/debts/summary"


def summary(client, direction):
    response = client.get(PATH, params={"direction": direction})
    assert response.status_code == 200
    return response.json()


def test_summary_by_owner_and_direction(client, portfolio):
    assert summary(client, "i_owe") == {
        "direction": "i_owe",
        "total_remaining": "1400.00",
        "active_count": 4,
        "overdue_count": 1,
        "closed_count": 1,
    }
    assert summary(client, "owed_to_me") == {
        "direction": "owed_to_me",
        "total_remaining": "100.00",
        "active_count": 1,
        "overdue_count": 0,
        "closed_count": 0,
    }


def test_empty_summary_and_archive_only(client, owner):
    empty = {
        "direction": "i_owe",
        "total_remaining": "0.00",
        "active_count": 0,
        "overdue_count": 0,
        "closed_count": 0,
    }
    assert summary(client, "i_owe") == empty
    with SessionLocal.begin() as session:
        session.add(
            Debt(
                user_id=owner,
                direction="i_owe",
                counterparty_name="Анна",
                initial_amount=500,
                remaining_amount=0,
                status="closed",
                closed_at=datetime.now(UTC),
            )
        )
    assert summary(client, "i_owe") == {**empty, "closed_count": 1}


def test_summary_includes_balances_beyond_first_page(client, owner):
    with SessionLocal.begin() as session:
        session.add_all(
            Debt(
                user_id=owner,
                direction="owed_to_me",
                counterparty_name="Мария",
                initial_amount=100,
                remaining_amount=Decimal("0.01"),
            )
            for _ in range(101)
        )

    result = summary(client, "owed_to_me")
    assert result["total_remaining"] == "1.01"
    assert result["active_count"] == 101
    assert result["overdue_count"] == 0


def test_summary_requires_direction(client, owner):
    for params in ({}, {"direction": "other"}):
        response = client.get(PATH, params=params)
        assert response.status_code == 422
        assert response.json()["code"] == "validation_error"
        assert response.json()["details"][0]["field"] == "direction"


def test_summary_requires_account(client):
    response = client.get(PATH, params={"direction": "i_owe"})
    assert response.status_code == 401
    assert response.json()["code"] == "unauthorized"
