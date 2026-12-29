import time
from decimal import Decimal

import pytest

from ledger import (
    DataFileError,
    Ledger,
    ValidationError,
    format_cents,
    parse_amount_to_cents,
)


# ---------- 金额解析 ----------

@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("25", 2500),
        ("25.5", 2550),
        ("25.50", 2550),
        ("0.01", 1),
        ("99999.99", 9_999_999),
        (Decimal("12.34"), 1234),
        (25.5, 2550),
        (" 8.60 ", 860),
        ("1,234.50", 123450),
    ],
)
def test_parse_amount_to_cents_ok(raw, expected):
    assert parse_amount_to_cents(raw) == expected


@pytest.mark.parametrize(
    "raw",
    ["", "  ", None, True, "abc", "0", "0.00", "-1", "25.555", "100000", "NaN", "Infinity"],
)
def test_parse_amount_to_cents_rejects(raw):
    with pytest.raises(ValidationError):
        parse_amount_to_cents(raw)


def test_format_cents():
    assert format_cents(0) == "0.00"
    assert format_cents(1) == "0.01"
    assert format_cents(2550) == "25.50"
    assert format_cents(200000) == "2000.00"
    assert format_cents(-105) == "-1.05"


# ---------- 账目 ----------

def test_add_entry_and_view(ledger):
    entry = ledger.add_entry(
        entry_type="expense",
        amount_cents=2500,
        category="餐饮",
        date_str="2026-12-29",
        note="  午饭  ",
    )
    assert entry.type == "expense"
    assert entry.amount_cents == 2500
    assert entry.category == "餐饮"
    assert entry.date == "2026-12-29"
    assert entry.note == "午饭"
    assert entry.source == "manual"
    assert entry.raw_text is None

    view = ledger.entry_view(entry)
    assert view["type_label"] == "支出"
    assert view["amount_display"] == "25.00"
    assert view["note"] == "午饭"

    income = ledger.add_entry(
        entry_type="income",
        amount_cents=200000,
        category="生活费",
        date_str="2026-12-30",
        note="这月生活费",
    )
    assert income.type == "income"
    assert ledger.entry_view(income)["type_label"] == "收入"


def test_entry_validation(ledger):
    base = {
        "entry_type": "expense",
        "amount_cents": 2500,
        "category": "餐饮",
        "date_str": "2026-12-30",
        "note": "午饭",
    }

    for bad_type in ["other", "", None, "转账"]:
        with pytest.raises(ValidationError):
            ledger.add_entry(**{**base, "entry_type": bad_type})

    with pytest.raises(ValidationError):
        ledger.add_entry(**{**base, "category": "生活费"})
    with pytest.raises(ValidationError):
        ledger.add_entry(**{**base, "entry_type": "income", "category": "餐饮"})

    for amount in [0, -1, True, "2500"]:
        with pytest.raises(ValidationError):
            ledger.add_entry(**{**base, "amount_cents": amount})

    for bad_date in ["2026-2-1", "2026-02-30", "2026-12-31"]:
        with pytest.raises(ValidationError):
            ledger.add_entry(**{**base, "date_str": bad_date})

    with pytest.raises(ValidationError):
        ledger.add_entry(**{**base, "note": "字" * 31})
    with pytest.raises(ValidationError):
        ledger.add_entry(**{**base, "note": "第一行\n第二行"})
    with pytest.raises(ValidationError):
        ledger.add_entry(**{**base, "source": "robot"})
    with pytest.raises(ValidationError):
        ledger.add_entry(**{**base, "source": "ai", "raw_text": ""})
    with pytest.raises(ValidationError):
        ledger.add_entry(**{**base, "source": "ai", "raw_text": "字" * 201})


def test_ai_source_keeps_raw_text(ledger):
    entry = ledger.add_entry(
        entry_type="expense",
        amount_cents=2500,
        category="餐饮",
        date_str="2026-12-29",
        note="午饭",
        source="ai",
        raw_text="  昨天午饭 25  ",
    )
    assert entry.source == "ai"
    assert entry.raw_text == "昨天午饭 25"
    assert ledger.entry_view(entry)["raw_text"] == "昨天午饭 25"


def test_manual_source_drops_raw_text(ledger):
    entry = ledger.add_entry(
        entry_type="expense",
        amount_cents=2500,
        category="餐饮",
        date_str="2026-12-30",
        source="manual",
        raw_text="这句不该被保存",
    )
    assert entry.raw_text is None


def test_persistence_roundtrip(tmp_path, clock):
    path = tmp_path / "data.json"
    original = Ledger(path, clock=clock)
    entry = original.add_entry(
        entry_type="expense",
        amount_cents=2500,
        category="餐饮",
        date_str="2026-12-30",
        note="午饭",
    )
    original.set_budget("2026-12", 200000)

    reloaded = Ledger(path, clock=clock)
    assert len(reloaded.entries) == 1
    assert reloaded.entries[0].id == entry.id
    assert reloaded.entries[0].note == "午饭"
    assert reloaded.budgets == {"2026-12": 200000}


def test_corrupt_data_file(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(DataFileError):
        Ledger(path)


def test_list_entries_sort_and_filters(ledger):
    first = ledger.add_entry(
        entry_type="expense",
        amount_cents=2500,
        category="餐饮",
        date_str="2026-12-28",
        note="午饭",
    )
    second = ledger.add_entry(
        entry_type="income",
        amount_cents=200000,
        category="生活费",
        date_str="2026-12-30",
        note="生活费",
    )
    time.sleep(0.002)
    third = ledger.add_entry(
        entry_type="expense",
        amount_cents=400,
        category="交通",
        date_str="2026-12-30",
        note="地铁",
    )

    assert [entry.id for entry in ledger.list_entries()] == [
        third.id,
        second.id,
        first.id,
    ]
    assert [
        entry.id for entry in ledger.list_entries(month="2026-12")
    ] == [third.id, second.id, first.id]
    assert ledger.list_entries(month="2026-11") == []
    assert [entry.id for entry in ledger.list_entries(entry_type="income")] == [
        second.id
    ]
    assert [entry.id for entry in ledger.list_entries(category="餐饮")] == [first.id]
    assert ledger.list_entries(entry_type="income", category="餐饮") == []
    assert [entry.id for entry in ledger.list_entries(entry_type="支出")] == [
        third.id,
        first.id,
    ]

    with pytest.raises(ValidationError):
        ledger.list_entries(month="2026-13")
    with pytest.raises(ValidationError):
        ledger.list_entries(entry_type="other")
    with pytest.raises(ValidationError):
        ledger.list_entries(category="不存在")


# ---------- 统计与预算 ----------

def test_summary(ledger):
    ledger.add_entry(
        entry_type="expense",
        amount_cents=2500,
        category="餐饮",
        date_str="2026-12-30",
        note="午饭",
    )
    ledger.add_entry(
        entry_type="income",
        amount_cents=200000,
        category="生活费",
        date_str="2026-12-30",
        note="生活费",
    )
    ledger.add_entry(
        entry_type="expense",
        amount_cents=500,
        category="交通",
        date_str="2026-11-01",
        note="公交",
    )

    december = ledger.summary(month="2026-12")
    assert december["entry_count"] == 2
    assert december["income_cents"] == 200000
    assert december["expense_cents"] == 2500
    assert december["balance_cents"] == 197500
    assert december["expense_by_category"]["餐饮"] == 2500
    assert sum(december["expense_by_category"].values()) == 2500
    assert december["budget_cents"] is None
    assert december["budget_remaining_cents"] is None
    assert december["budget_over"] is False

    november = ledger.summary(month="2026-11")
    assert november["expense_cents"] == 500
    assert november["income_cents"] == 0
    assert november["balance_cents"] == -500

    empty = ledger.summary(month="2026-10")
    assert empty["income_cents"] == 0
    assert empty["expense_cents"] == 0
    assert empty["entry_count"] == 0
    assert all(cents == 0 for cents in empty["expense_by_category"].values())

    overall = ledger.summary()
    assert overall["income_cents"] == 200000
    assert overall["expense_cents"] == 3000
    assert overall["budget_cents"] is None


def test_budget(ledger):
    ledger.add_entry(
        entry_type="expense",
        amount_cents=160000,
        category="餐饮",
        date_str="2026-12-15",
        note="聚餐",
    )
    ledger.set_budget("2026-12", 200000)
    summary = ledger.summary(month="2026-12")
    assert summary["budget_cents"] == 200000
    assert summary["budget_remaining_cents"] == 40000
    assert summary["budget_over"] is False

    ledger.add_entry(
        entry_type="expense",
        amount_cents=50000,
        category="娱乐",
        date_str="2026-12-20",
        note="电影",
    )
    summary = ledger.summary(month="2026-12")
    assert summary["expense_cents"] == 210000
    assert summary["budget_remaining_cents"] == -10000
    assert summary["budget_over"] is True

    # 收入不计入预算
    ledger.add_entry(
        entry_type="income",
        amount_cents=300000,
        category="生活费",
        date_str="2026-12-21",
        note="生活费",
    )
    assert ledger.summary(month="2026-12")["expense_cents"] == 210000

    ledger.clear_budget("2026-12")
    summary = ledger.summary(month="2026-12")
    assert summary["budget_cents"] is None
    assert summary["budget_remaining_cents"] is None
    assert summary["budget_over"] is False


def test_budget_validation(ledger):
    with pytest.raises(ValidationError):
        ledger.set_budget("2026-13", 200000)
    with pytest.raises(ValidationError):
        ledger.set_budget("2026-12", 0)
    with pytest.raises(ValidationError):
        ledger.set_budget("2026-12", -1)
    with pytest.raises(ValidationError):
        ledger.set_budget("2026-12", "abc")
    assert ledger.get_budget("2026-12") is None
    ledger.clear_budget("2026-12")


# ---------- 模型抽取结果的校验 ----------

def test_ai_draft_valid_expense_does_not_write(ledger):
    draft = ledger.ai_draft(
        "昨天午饭 25",
        {
            "type": "expense",
            "amount_cents": 2500,
            "category": "餐饮",
            "date": "2026-12-29",
            "note": "午饭",
        },
    )
    assert draft["type"] == "expense"
    assert draft["type_label"] == "支出"
    assert draft["amount_cents"] == 2500
    assert draft["amount_display"] == "25.00"
    assert draft["category"] == "餐饮"
    assert draft["date"] == "2026-12-29"
    assert draft["note"] == "午饭"
    assert draft["raw_text"] == "昨天午饭 25"
    assert draft["source"] == "ai"
    assert ledger.entries == []


def test_ai_draft_income(ledger):
    draft = ledger.ai_draft(
        "这月发了 2000 生活费",
        {
            "type": "income",
            "amount_cents": 200000,
            "category": "生活费",
            "date": "2026-12-30",
            "note": "发了",
        },
    )
    assert draft["type"] == "income"
    assert draft["type_label"] == "收入"
    assert draft["amount_cents"] == 200000


def test_ai_draft_accepts_chinese_type_and_string_amount(ledger):
    draft = ledger.ai_draft(
        "午饭 25",
        {
            "type": "支出",
            "amount_cents": "2500",
            "category": "餐饮",
            "date": "2026-12-30",
            "note": None,
        },
    )
    assert draft["type"] == "expense"
    assert draft["amount_cents"] == 2500
    assert draft["note"] == ""

    draft = ledger.ai_draft(
        "午饭 25",
        {
            "type": "expense",
            "amount_cents": 2500.0,
            "category": "餐饮",
            "date": "2026-12-30",
        },
    )
    assert draft["amount_cents"] == 2500
    assert draft["note"] == ""


def test_ai_draft_rejects_hallucinated_amount(ledger):
    with pytest.raises(ValidationError):
        ledger.ai_draft(
            "昨天午饭 25",
            {
                "type": "expense",
                "amount_cents": 2600,
                "category": "餐饮",
                "date": "2026-12-29",
            },
        )


def test_ai_draft_ignores_count_and_date_numbers(ledger):
    with pytest.raises(ValidationError):
        ledger.ai_draft(
            "今天买了 4 个包子，花了 8 块",
            {
                "type": "expense",
                "amount_cents": 400,
                "category": "餐饮",
                "date": "2026-12-30",
            },
        )

    with pytest.raises(ValidationError):
        ledger.ai_draft(
            "2026年12月30日午饭 25",
            {
                "type": "expense",
                "amount_cents": 202600,
                "category": "餐饮",
                "date": "2026-12-30",
            },
        )

    draft = ledger.ai_draft(
        "2026年12月30日午饭 25",
        {
            "type": "expense",
            "amount_cents": 2500,
            "category": "餐饮",
            "date": "2026-12-30",
        },
    )
    assert draft["amount_cents"] == 2500


def test_ai_draft_amount_fraction(ledger):
    draft = ledger.ai_draft(
        "午饭 25.5",
        {
            "type": "expense",
            "amount_cents": 2550,
            "category": "餐饮",
            "date": "2026-12-30",
        },
    )
    assert draft["amount_display"] == "25.50"


def test_ai_draft_validation(ledger):
    base_text = "午饭 25"
    base = {
        "type": "expense",
        "amount_cents": 2500,
        "category": "餐饮",
        "date": "2026-12-30",
        "note": "午饭",
    }

    with pytest.raises(ValidationError):
        ledger.ai_draft(base_text, {**base, "type": "other"})
    with pytest.raises(ValidationError):
        ledger.ai_draft(base_text, {**base, "category": "生活费"})
    with pytest.raises(ValidationError):
        ledger.ai_draft(base_text, {**base, "type": "income"})
    with pytest.raises(ValidationError):
        ledger.ai_draft(base_text, {**base, "amount_cents": 0})
    with pytest.raises(ValidationError):
        ledger.ai_draft(base_text, {**base, "date": "2026-12-31"})
    with pytest.raises(ValidationError):
        ledger.ai_draft(base_text, {**base, "date": "2026-02-30"})
    with pytest.raises(ValidationError):
        ledger.ai_draft(base_text, {**base, "note": "字" * 31})
    with pytest.raises(ValidationError):
        ledger.ai_draft("", base)
    with pytest.raises(ValidationError):
        ledger.ai_draft("字" * 201, base)
    with pytest.raises(ValidationError):
        ledger.ai_draft(base_text, "not a dict")
