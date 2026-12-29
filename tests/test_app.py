import pytest


def add_entry(client, **overrides):
    payload = {
        "type": "expense",
        "amount": "25",
        "category": "餐饮",
        "date": "2026-12-30",
        "note": "午饭",
    }
    payload.update(overrides)
    return client.post("/api/entries", json=payload)


def test_index_page(client):
    response = client.get("/")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "个人账本" in html
    for element_id in [
        "ai-text",
        "confirm-form",
        "entry-form",
        "filter-month",
        "budget-input",
        "summary-categories",
    ]:
        assert element_id in html


def test_state_shape(client):
    response = client.get("/api/state")
    assert response.status_code == 200
    state = response.get_json()
    assert state["today"] == "2026-12-30"
    assert set(state["categories"]) == {"expense", "income"}
    assert "餐饮" in state["categories"]["expense"]
    assert "生活费" in state["categories"]["income"]
    assert state["max_sentence_length"] == 200
    assert isinstance(state["ai_enabled"], bool)
    assert state["entries"] == []
    assert state["summary"]["income_cents"] == 0
    assert state["summary"]["expense_cents"] == 0
    assert state["summary"]["budget_cents"] is None
    assert state["summary"]["budget_over"] is False


def test_add_expense_and_income(client):
    expense = add_entry(client, amount="25.5", note="午饭")
    assert expense.status_code == 201
    entry = expense.get_json()["entry"]
    assert entry["type"] == "expense"
    assert entry["amount_cents"] == 2550
    assert entry["amount_display"] == "25.50"
    assert entry["type_label"] == "支出"
    assert entry["note"] == "午饭"

    income = add_entry(
        client,
        type="income",
        amount="2000",
        category="生活费",
        note="这月生活费",
    )
    assert income.status_code == 201

    state = client.get("/api/state?month=2026-12").get_json()
    assert state["summary"]["income_cents"] == 200000
    assert state["summary"]["expense_cents"] == 2550
    assert state["summary"]["balance_cents"] == 197450
    assert state["summary"]["expense_by_category"]["餐饮"] == 2550
    assert state["summary"]["entry_count"] == 2


def test_entry_validation_errors(client):
    assert add_entry(client, amount="0").status_code == 400
    assert add_entry(client, amount="-1").status_code == 400
    assert add_entry(client, amount="25.555").status_code == 400
    assert add_entry(client, amount="abc").status_code == 400
    assert add_entry(client, type="other").status_code == 400
    assert add_entry(client, category="生活费").status_code == 400
    assert add_entry(client, type="income", category="餐饮").status_code == 400
    assert add_entry(client, date="2026-12-31").status_code == 400
    assert add_entry(client, date="2026-02-30").status_code == 400
    assert add_entry(client, note="字" * 31).status_code == 400
    assert add_entry(client, source="ai", raw_text="").status_code == 400


def test_entries_filters(client):
    assert add_entry(client, date="2026-12-30", category="餐饮").status_code == 201
    assert add_entry(
        client,
        type="income",
        amount="2000",
        category="生活费",
        date="2026-12-30",
    ).status_code == 201
    assert add_entry(
        client,
        amount="4",
        category="交通",
        date="2026-11-01",
    ).status_code == 201

    december = client.get("/api/entries?month=2026-12").get_json()["entries"]
    assert len(december) == 2
    expenses = client.get("/api/entries?type=expense").get_json()["entries"]
    assert len(expenses) == 2
    food = client.get("/api/entries?category=餐饮").get_json()["entries"]
    assert len(food) == 1
    none = client.get("/api/entries?type=income&category=餐饮").get_json()["entries"]
    assert none == []

    assert client.get("/api/entries?month=2026-13").status_code == 400
    assert client.get("/api/entries?type=other").status_code == 400
    assert client.get("/api/entries?category=nope").status_code == 400


def test_delete_entry(client):
    entry = add_entry(client).get_json()["entry"]
    response = client.delete(f"/api/entries/{entry['id']}")
    assert response.status_code == 200

    state = client.get("/api/state").get_json()
    assert state["entries"] == []
    assert state["summary"]["expense_cents"] == 0

    missing = client.delete("/api/entries/nope")
    assert missing.status_code == 404


def test_budget_api(client):
    response = client.put(
        "/api/budget",
        json={"month": "2026-12", "amount": "2000"},
    )
    assert response.status_code == 200

    summary = client.get("/api/summary?month=2026-12").get_json()
    assert summary["budget_cents"] == 200000
    assert summary["budget_remaining_cents"] == 200000
    assert summary["budget_over"] is False

    assert add_entry(client, amount="1600").status_code == 201
    summary = client.get("/api/summary?month=2026-12").get_json()
    assert summary["budget_remaining_cents"] == 40000
    assert summary["budget_over"] is False

    assert add_entry(client, amount="500", category="娱乐").status_code == 201
    summary = client.get("/api/summary?month=2026-12").get_json()
    assert summary["budget_remaining_cents"] == -10000
    assert summary["budget_over"] is True

    # 收入不影响预算
    assert add_entry(
        client,
        type="income",
        amount="3000",
        category="生活费",
    ).status_code == 201
    assert client.get("/api/summary?month=2026-12").get_json()["budget_over"] is True

    cleared = client.delete("/api/budget/2026-12")
    assert cleared.status_code == 200
    summary = client.get("/api/summary?month=2026-12").get_json()
    assert summary["budget_cents"] is None
    assert summary["budget_remaining_cents"] is None
    assert summary["budget_over"] is False


def test_budget_validation(client):
    assert client.put(
        "/api/budget", json={"month": "2026-13", "amount": "2000"}
    ).status_code == 400
    assert client.put(
        "/api/budget", json={"month": "2026-12", "amount": "0"}
    ).status_code == 400
    assert client.put(
        "/api/budget", json={"month": "2026-12", "amount": "abc"}
    ).status_code == 400


def test_state_filters_only_entries(client):
    assert add_entry(client, amount="25", category="餐饮").status_code == 201
    assert add_entry(
        client,
        type="income",
        amount="2000",
        category="生活费",
    ).status_code == 201

    state = client.get("/api/state?month=2026-12&type=expense&category=餐饮").get_json()
    assert len(state["entries"]) == 1
    # 概览按月份，不受列表的类型/类别筛选影响
    assert state["summary"]["income_cents"] == 200000
    assert state["summary"]["expense_cents"] == 2500


def test_summary_all_time(client):
    assert add_entry(client, amount="25").status_code == 201
    assert add_entry(client, date="2026-11-30", amount="10").status_code == 201
    summary = client.get("/api/summary").get_json()
    assert summary["month"] is None
    assert summary["expense_cents"] == 3500
    assert summary["budget_cents"] is None


def test_core_flow_without_ai(client):
    # 手工记账、统计、预算全流程，不依赖任何模型
    assert add_entry(client, amount="25", note="午饭").status_code == 201
    assert add_entry(
        client,
        type="income",
        amount="2000",
        category="生活费",
    ).status_code == 201
    assert client.put(
        "/api/budget", json={"month": "2026-12", "amount": "20"}
    ).status_code == 200

    state = client.get("/api/state?month=2026-12").get_json()
    assert state["summary"]["income_cents"] == 200000
    assert state["summary"]["expense_cents"] == 2500
    assert state["summary"]["budget_over"] is True
    assert len(state["entries"]) == 2


def test_bad_json_body(client):
    response = client.post(
        "/api/entries",
        data="not json",
        content_type="application/json",
    )
    assert response.status_code == 400
    assert "JSON" in response.get_json()["error"]
