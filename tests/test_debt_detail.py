from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

PATH = "/api/v1/debts"


def test_detail_preserves_amounts_and_reminders(client, owner):
    due_date = datetime.now(ZoneInfo("Europe/Moscow")).date() + timedelta(days=7)
    payload = {
        "direction": "owed_to_me",
        "counterparty_name": "Иван",
        "amount": "2500.45",
        "due_date": due_date.isoformat(),
        "comment": "За билеты",
        "remind_enabled": True,
        "remind_days_before": [3, 1, 0],
        "remind_time": "08:05",
    }
    created = client.post(PATH, json=payload)
    assert created.status_code == 201

    response = client.get(f"{PATH}/{created.json()['id']}")
    assert response.status_code == 200
    body = response.json()
    assert body == created.json()
    assert body["initial_amount"] == body["remaining_amount"] == payload["amount"]
    assert body["repaid_amount"] == "0.00"
    assert body["status"] == "active"
    for field in ("due_date", "remind_enabled", "remind_days_before", "remind_time"):
        assert body[field] == payload[field]


def test_detail_matches_list_for_open_and_closed_debts(client, portfolio):
    for state in ("active", "closed"):
        page = client.get(PATH, params={"state": state})
        assert page.status_code == 200
        items = page.json()["items"]
        assert items
        for item in items:
            response = client.get(f"{PATH}/{item['id']}")
            assert response.status_code == 200
            assert response.json() == item


def test_foreign_and_missing_debts_return_same_error(client, portfolio):
    foreign = client.get(f"{PATH}/{portfolio['Чужой долг']}")
    missing = client.get(f"{PATH}/{2**63 - 1}")
    assert foreign.status_code == missing.status_code == 404
    assert foreign.json() == missing.json() == {
        "code": "debt_not_found",
        "message": "Долг не найден",
        "details": [],
    }


def test_detail_requires_account(client):
    response = client.get(f"{PATH}/1")
    assert response.status_code == 401
    assert response.json()["code"] == "unauthorized"


def test_invalid_debt_id(client, owner):
    for debt_id in ("abc", -1, 0, 2**63):
        response = client.get(f"{PATH}/{debt_id}")
        assert response.status_code == 422
        assert response.json()["code"] == "validation_error"
        assert response.json()["details"][0]["field"] == "debt_id"
