"""个人账本的核心业务逻辑（纯 Python，不依赖 Flask）。

金额一律用整数分；日期可以注入 clock，方便测试。
"""
from __future__ import annotations

import json
import os
import re
import tempfile
import uuid
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Callable

EXPENSE_CATEGORIES: tuple[str, ...] = ("餐饮", "交通", "日用", "学习", "娱乐", "其他")
INCOME_CATEGORIES: tuple[str, ...] = ("生活费", "兼职", "奖学金", "其他")
CATEGORIES: dict[str, tuple[str, ...]] = {
    "expense": EXPENSE_CATEGORIES,
    "income": INCOME_CATEGORIES,
}
TYPE_LABELS: dict[str, str] = {"expense": "支出", "income": "收入"}
TYPES: tuple[str, ...] = ("expense", "income")

MIN_AMOUNT_CENTS = 1
MAX_AMOUNT_CENTS = 9_999_999  # 99999.99 元
MAX_NOTE_LEN = 30
MAX_RAW_SENTENCE_LEN = 200

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
_AMOUNT_TOKEN_RE = re.compile(r"(?<![\d.])\d[\d,]*(?:\.\d+)?(?![\d.])")
_DATE_STRIP_PATTERNS = (
    re.compile(r"\d{4}\s*[-/年]\s*\d{1,2}\s*[-/月]\s*\d{1,2}\s*[日号]?"),
    re.compile(r"\d{4}\s*年"),
    re.compile(r"\d{1,2}\s*月\s*\d{1,2}\s*[日号]"),
    re.compile(r"\d{1,2}\s*月"),
    re.compile(r"\d{1,2}\s*[日号]"),
    re.compile(r"\d{1,2}:\d{2}(?::\d{2})?"),
)
_COUNT_STRIP_PATTERN = re.compile(r"\d+\s*(?:[个位人份道题次天周年月日号]\s*)+")


class LedgerError(ValueError):
    """业务错误的基类；消息可以直接展示给用户。"""


class ValidationError(LedgerError):
    """用户输入不合法。"""


class NotFoundError(LedgerError):
    """对象不存在。"""


class DataFileError(LedgerError):
    """数据文件损坏或无法读取。"""


def format_cents(cents: int) -> str:
    """把整数分显示成元，例如 2500 -> '25.00'。"""
    sign = "-" if cents < 0 else ""
    cents = abs(cents)
    return f"{sign}{cents // 100}.{cents % 100:02d}"


def parse_amount_to_cents(value: Any) -> int:
    """把用户输入的元（最多两位小数）转成整数分。"""
    if value is None or isinstance(value, bool):
        raise ValidationError("金额不能为空")
    text = str(value).strip()
    if not text:
        raise ValidationError("金额不能为空")
    text = text.replace(",", "")
    if not text:
        raise ValidationError("金额格式不正确，例如 25 或 25.50")
    try:
        amount = Decimal(text)
    except InvalidOperation:
        raise ValidationError("金额格式不正确，例如 25 或 25.50") from None
    if not amount.is_finite():
        raise ValidationError("金额格式不正确")
    if amount.as_tuple().exponent < -2:
        raise ValidationError("金额最多两位小数")
    if amount <= 0:
        raise ValidationError("金额必须大于 0")
    if amount > Decimal("99999.99"):
        raise ValidationError("单笔金额不能超过 99999.99 元")
    return int(amount * 100)


@dataclass
class Entry:
    id: str
    type: str
    amount_cents: int
    category: str
    date: str
    note: str
    created_at: str
    source: str = "manual"
    raw_text: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "type": self.type,
            "amount_cents": self.amount_cents,
            "category": self.category,
            "date": self.date,
            "note": self.note,
            "created_at": self.created_at,
            "source": self.source,
            "raw_text": self.raw_text,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Entry":
        return cls(
            id=str(data["id"]),
            type=str(data["type"]),
            amount_cents=int(data["amount_cents"]),
            category=str(data["category"]),
            date=str(data["date"]),
            note=str(data.get("note", "")),
            created_at=str(data["created_at"]),
            source=str(data.get("source", "manual")),
            raw_text=str(data["raw_text"]) if data.get("raw_text") is not None else None,
        )


class Ledger:
    """一个本地个人账本：账目和月度预算都在这个对象里。"""

    def __init__(
        self,
        path: str | os.PathLike[str] | None = None,
        clock: Callable[[], date] | None = None,
    ) -> None:
        self.path = Path(path) if path is not None else None
        self.clock = clock or date.today
        self.version = 2
        self.entries: list[Entry] = []
        self.budgets: dict[str, int] = {}
        if self.path is not None and self.path.exists():
            self.load()

    # ---------- 时间 ----------

    def today(self) -> date:
        value = self.clock()
        if isinstance(value, datetime):
            value = value.date()
        if not isinstance(value, date):
            raise TypeError("clock 必须返回 date")
        return value

    # ---------- 持久化 ----------

    def _payload(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "entries": [entry.to_dict() for entry in self.entries],
            "budgets": dict(self.budgets),
        }

    def save(self) -> None:
        """原子写入：先写临时文件，再 os.replace。"""
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(
            prefix=".ledger-", suffix=".tmp", dir=str(self.path.parent)
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(self._payload(), handle, ensure_ascii=False, indent=2)
                handle.write("\n")
            os.replace(tmp_name, self.path)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise

    def load(self) -> None:
        if self.path is None or not self.path.exists():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise DataFileError(f"无法读取数据文件：{exc}") from exc
        if not isinstance(raw, dict):
            raise DataFileError("数据文件格式不正确")
        try:
            entries = [Entry.from_dict(item) for item in raw.get("entries", [])]
            budgets = {
                str(key): int(value)
                for key, value in (raw.get("budgets") or {}).items()
            }
        except (KeyError, TypeError, ValueError) as exc:
            raise DataFileError(f"数据文件内容不完整：{exc}") from exc
        self.version = int(raw.get("version", 2))
        self.entries = entries
        self.budgets = budgets

    # ---------- 校验 ----------

    def _validate_type(self, value: Any) -> str:
        if value in {"支出", "expense"}:
            return "expense"
        if value in {"收入", "income"}:
            return "income"
        raise ValidationError("类型必须是支出或收入")

    def _validate_category(self, entry_type: str, category: Any) -> str:
        if category not in CATEGORIES[entry_type]:
            raise ValidationError("类别不在该类型的可选范围内")
        return str(category)

    def _validate_amount_cents(self, amount_cents: Any) -> int:
        if isinstance(amount_cents, bool) or not isinstance(amount_cents, int):
            raise ValidationError("金额必须是整数分")
        if amount_cents < MIN_AMOUNT_CENTS:
            raise ValidationError("金额必须大于 0")
        if amount_cents > MAX_AMOUNT_CENTS:
            raise ValidationError("单笔金额不能超过 99999.99 元")
        return amount_cents

    def _validate_note(self, note: Any) -> str:
        if note is None:
            return ""
        if not isinstance(note, str):
            raise ValidationError("备注必须是文本")
        text = note.strip()
        if len(text) > MAX_NOTE_LEN:
            raise ValidationError(f"备注不能超过 {MAX_NOTE_LEN} 个字符")
        if any(ch in "\r\n\t" for ch in text):
            raise ValidationError("备注不能包含换行或制表符")
        return text

    def _validate_date_str(self, date_str: Any) -> None:
        if not isinstance(date_str, str) or not _DATE_RE.match(date_str):
            raise ValidationError("日期格式必须是 YYYY-MM-DD")
        try:
            parsed = date.fromisoformat(date_str)
        except ValueError:
            raise ValidationError("日期不存在，例如 2026-02-30") from None
        if parsed > self.today():
            raise ValidationError("日期不能晚于今天")

    def _validate_month(self, month: Any) -> str:
        if not isinstance(month, str) or not _MONTH_RE.match(month):
            raise ValidationError("月份格式必须是 YYYY-MM")
        return month

    # ---------- 账目 ----------

    def add_entry(
        self,
        *,
        entry_type: Any,
        amount_cents: Any,
        category: Any,
        date_str: Any,
        note: Any = "",
        source: str = "manual",
        raw_text: str | None = None,
    ) -> Entry:
        entry_type = self._validate_type(entry_type)
        amount_cents = self._validate_amount_cents(amount_cents)
        category = self._validate_category(entry_type, category)
        self._validate_date_str(date_str)
        note_text = self._validate_note(note)
        if source not in {"manual", "ai"}:
            raise ValidationError("账目来源不合法")
        if source == "ai":
            if not isinstance(raw_text, str) or not raw_text.strip():
                raise ValidationError("AI 记账必须保留原始句子")
            if len(raw_text.strip()) > MAX_RAW_SENTENCE_LEN:
                raise ValidationError("一句话不能超过 200 个字符")
            raw_text = raw_text.strip()
        else:
            raw_text = None

        entry = Entry(
            id="e_" + uuid.uuid4().hex[:10],
            type=entry_type,
            amount_cents=amount_cents,
            category=category,
            date=date_str,
            note=note_text,
            created_at=datetime.now().astimezone().isoformat(timespec="microseconds"),
            source=source,
            raw_text=raw_text,
        )
        self.entries.append(entry)
        self.save()
        return entry

    def get_entry(self, entry_id: str) -> Entry:
        for entry in self.entries:
            if entry.id == entry_id:
                return entry
        raise NotFoundError("账目不存在")

    def delete_entry(self, entry_id: str) -> None:
        entry = self.get_entry(entry_id)
        self.entries.remove(entry)
        self.save()

    def list_entries(
        self,
        month: str | None = None,
        entry_type: str | None = None,
        category: str | None = None,
    ) -> list[Entry]:
        """按日期、创建时间倒序；可按月份、类型、类别筛选。"""
        if month is not None:
            self._validate_month(month)
        if entry_type is not None:
            entry_type = self._validate_type(entry_type)
        if category is not None:
            if category not in EXPENSE_CATEGORIES and category not in INCOME_CATEGORIES:
                raise ValidationError("类别不存在")
        result = [
            entry
            for entry in self.entries
            if (month is None or entry.date[:7] == month)
            and (entry_type is None or entry.type == entry_type)
            and (category is None or entry.category == category)
        ]
        result.sort(key=lambda item: (item.date, item.created_at), reverse=True)
        return result

    def entry_view(self, entry: Entry) -> dict[str, Any]:
        return {
            "id": entry.id,
            "type": entry.type,
            "type_label": TYPE_LABELS[entry.type],
            "amount_cents": entry.amount_cents,
            "amount_display": format_cents(entry.amount_cents),
            "category": entry.category,
            "date": entry.date,
            "note": entry.note,
            "created_at": entry.created_at,
            "source": entry.source,
            "raw_text": entry.raw_text,
        }

    # ---------- 预算 ----------

    def set_budget(self, month: Any, amount_cents: Any) -> None:
        month = self._validate_month(month)
        amount_cents = self._validate_amount_cents(amount_cents)
        self.budgets[month] = amount_cents
        self.save()

    def clear_budget(self, month: Any) -> None:
        month = self._validate_month(month)
        self.budgets.pop(month, None)
        self.save()

    def get_budget(self, month: Any) -> int | None:
        month = self._validate_month(month)
        return self.budgets.get(month)

    # ---------- 统计 ----------

    def summary(self, month: str | None = None) -> dict[str, Any]:
        entries = self.list_entries(month=month)
        income = sum(entry.amount_cents for entry in entries if entry.type == "income")
        expense = sum(entry.amount_cents for entry in entries if entry.type == "expense")
        expense_by_category = {category: 0 for category in EXPENSE_CATEGORIES}
        for entry in entries:
            if entry.type == "expense":
                expense_by_category[entry.category] = (
                    expense_by_category.get(entry.category, 0) + entry.amount_cents
                )
        budget_cents = self.budgets.get(month) if month is not None else None
        remaining = budget_cents - expense if budget_cents is not None else None
        return {
            "month": month,
            "entry_count": len(entries),
            "income_cents": income,
            "expense_cents": expense,
            "balance_cents": income - expense,
            "expense_by_category": expense_by_category,
            "budget_cents": budget_cents,
            "budget_remaining_cents": remaining,
            "budget_over": bool(budget_cents is not None and expense > budget_cents),
        }

    # ---------- 模型抽取结果的校验 ----------

    def _amount_appears_in_text(self, text: str, amount_cents: int) -> bool:
        """在原始句子里找阿拉伯数字，避免模型凭空编一个金额。"""
        cleaned = text
        for pattern in _DATE_STRIP_PATTERNS:
            cleaned = pattern.sub(" ", cleaned)
        cleaned = _COUNT_STRIP_PATTERN.sub(" ", cleaned)
        for match in _AMOUNT_TOKEN_RE.finditer(cleaned):
            token = match.group(0).replace(",", "")
            try:
                value = Decimal(token)
            except InvalidOperation:
                continue
            if not value.is_finite() or value.as_tuple().exponent < -2:
                continue
            if int(value * 100) == amount_cents:
                return True
        return False

    def ai_draft(self, raw_text: Any, data: Any) -> dict[str, Any]:
        """校验模型抽出来的字段，返回一份“等待人确认”的草稿；不写账本。"""
        if not isinstance(raw_text, str) or not raw_text.strip():
            raise ValidationError("AI 记账必须保留原始句子")
        raw_text = raw_text.strip()
        if len(raw_text) > MAX_RAW_SENTENCE_LEN:
            raise ValidationError(f"一句话不能超过 {MAX_RAW_SENTENCE_LEN} 个字符")
        if not isinstance(data, dict):
            raise ValidationError("模型返回的不是 JSON 对象")

        entry_type = self._validate_type(data.get("type"))
        amount = data.get("amount_cents")
        if isinstance(amount, bool):
            raise ValidationError("模型返回的金额不是整数分")
        if isinstance(amount, float) and amount.is_integer():
            amount = int(amount)
        elif isinstance(amount, str) and amount.strip().isdigit():
            amount = int(amount.strip())
        if not isinstance(amount, int):
            raise ValidationError("模型返回的金额不是整数分")
        amount = self._validate_amount_cents(amount)
        if not self._amount_appears_in_text(raw_text, amount):
            raise ValidationError("模型给出的金额没有出现在原句里，请手工填写")

        category = self._validate_category(entry_type, data.get("category"))
        date_str = data.get("date")
        self._validate_date_str(date_str)
        note = self._validate_note(data.get("note", ""))

        return {
            "type": entry_type,
            "type_label": TYPE_LABELS[entry_type],
            "amount_cents": amount,
            "amount_display": format_cents(amount),
            "category": category,
            "date": date_str,
            "note": note,
            "raw_text": raw_text,
            "source": "ai",
        }
