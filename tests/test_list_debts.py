PATH = "/api/v1/debts"


def get_page(client, **params):
    response = client.get(PATH, params=params)
    assert response.status_code == 200
    return response.json()


def names(page):
    return [item["counterparty_name"] for item in page["items"]]


def test_empty_list_and_validation(client, owner):
    assert get_page(client) == {"total": 0, "items": []}
    for params in [
        {"limit": 0},
        {"limit": 101},
        {"offset": -1},
        {"sort": "bad"},
        {"direction": "bad"},
        {"status": "bad"},
        {"state": "bad"},
    ]:
        response = client.get(PATH, params=params)
        assert response.status_code == 422
        assert response.json()["code"] == "validation_error"


def test_list_requires_account(client):
    assert client.get(PATH).status_code == 401


def test_only_owner_debts_and_separate_archive(client, portfolio):
    page = get_page(client)
    assert page["total"] == 5
    assert names(page) == ["Анна", "Борис", "Вера", "Георгий", "Дарья"]
    first = page["items"][0]
    assert (first["status"], first["overdue_days"]) == ("overdue", 1)
    assert first["repaid_amount"] == "400.00"
    assert all(item["status"] == "active" for item in page["items"][1:])

    archive = get_page(client, state="closed")
    assert archive == get_page(client, status="closed")
    assert names(archive) == ["Елена"]
    closed = archive["items"][0]
    assert closed["status"] == "closed"
    assert closed["remaining_amount"] == "0.00"
    assert closed["overdue_days"] == 0
    assert closed["closed_at"].endswith("Z")


def test_filters_and_search(client, portfolio):
    assert names(get_page(client, direction="owed_to_me")) == ["Борис"]
    assert get_page(client, direction="i_owe")["total"] == 4
    assert names(get_page(client, search="  аНН  ")) == ["Анна"]
    assert names(get_page(client, search="бИлЕтЫ")) == ["Борис"]
    assert names(get_page(client, search="%_")) == ["Борис"]
    assert get_page(client, search="Чужой")["total"] == 0
    assert get_page(client, state="closed", status="overdue")["total"] == 0
    assert names(get_page(client, status="overdue")) == ["Анна"]
    assert names(get_page(client, status="due_soon")) == ["Борис", "Вера"]
    assert names(get_page(client, status="in_time")) == ["Георгий"]
    assert names(get_page(client, status="no_due_date")) == ["Дарья"]
    assert get_page(client, status="active")["total"] == 4


def test_sort_and_pagination(client, portfolio):
    assert names(get_page(client, sort="due_date_desc")) == [
        "Георгий",
        "Вера",
        "Борис",
        "Анна",
        "Дарья",
    ]
    assert names(get_page(client, sort="created_desc", limit=2)) == ["Дарья", "Георгий"]
    page = get_page(client, direction="i_owe", sort="amount_desc", limit=2, offset=1)
    assert page["total"] == 4
    assert names(page) == ["Дарья", "Георгий"]
    assert get_page(client, offset=5) == {"total": 5, "items": []}
