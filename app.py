"""个人账本的 Flask 入口：只负责 HTTP 进出，业务逻辑在 ledger.py。"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Callable

from flask import Flask, jsonify, render_template, request

from ledger import (
    CATEGORIES,
    MAX_RAW_SENTENCE_LEN,
    DataFileError,
    Ledger,
    LedgerError,
    NotFoundError,
    ValidationError,
    parse_amount_to_cents,
)
from llm import (
    LLMConfig,
    LLMError,
    LLMExtractor,
    LLMNotConfigured,
    load_dotenv,
)

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_DATA_PATH = BASE_DIR / "data" / "ledger.json"


def create_app(
    ledger_path: str | os.PathLike[str] | None = None,
    clock: Any = None,
    llm_parse: Callable[[str, dict[str, Any]], dict[str, Any]] | None = None,
    load_env: bool = True,
) -> Flask:
    app = Flask(__name__)
    app.json.ensure_ascii = False

    if load_env:
        load_dotenv(BASE_DIR / ".env")

    path = (
        Path(ledger_path)
        if ledger_path is not None
        else Path(os.environ.get("LEDGER_PATH", DEFAULT_DATA_PATH))
    )
    ledger = Ledger(path, clock=clock)
    app.extensions["ledger"] = ledger

    if llm_parse is None:
        extractor = LLMExtractor(LLMConfig.from_env())
        ai_enabled = extractor.enabled
        parse_with_llm = extractor.parse
    else:
        ai_enabled = True
        parse_with_llm = llm_parse
    app.extensions["llm_parse"] = parse_with_llm
    app.extensions["ai_enabled"] = ai_enabled

    def payload() -> dict[str, Any]:
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            raise ValidationError("请求体必须是 JSON 对象")
        return data

    def query_filters() -> tuple[str | None, str | None, str | None]:
        return (
            request.args.get("month") or None,
            request.args.get("type") or None,
            request.args.get("category") or None,
        )

    @app.errorhandler(LedgerError)
    def handle_ledger_error(exc: LedgerError):
        status = 400
        if isinstance(exc, NotFoundError):
            status = 404
        elif isinstance(exc, DataFileError):
            status = 500
        return jsonify({"error": str(exc)}), status

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/api/state")
    def api_state():
        month, entry_type, category = query_filters()
        entries = ledger.list_entries(
            month=month, entry_type=entry_type, category=category
        )
        summary = ledger.summary(month=month)
        return jsonify(
            {
                "today": ledger.today().isoformat(),
                "categories": {
                    key: list(value) for key, value in CATEGORIES.items()
                },
                "max_sentence_length": MAX_RAW_SENTENCE_LEN,
                "ai_enabled": ai_enabled,
                "month": month,
                "entries": [ledger.entry_view(entry) for entry in entries],
                "summary": summary,
            }
        )

    @app.get("/api/entries")
    def api_entries():
        month, entry_type, category = query_filters()
        entries = ledger.list_entries(
            month=month, entry_type=entry_type, category=category
        )
        return jsonify({"entries": [ledger.entry_view(entry) for entry in entries]})

    @app.get("/api/summary")
    def api_summary():
        month, _entry_type, _category = query_filters()
        return jsonify(ledger.summary(month=month))

    @app.post("/api/entries")
    def api_add_entry():
        data = payload()
        amount_cents = parse_amount_to_cents(data.get("amount"))
        entry = ledger.add_entry(
            entry_type=data.get("type"),
            amount_cents=amount_cents,
            category=data.get("category"),
            date_str=data.get("date"),
            note=data.get("note", ""),
            source=data.get("source", "manual"),
            raw_text=data.get("raw_text"),
        )
        return jsonify({"entry": ledger.entry_view(entry)}), 201

    @app.delete("/api/entries/<entry_id>")
    def api_delete_entry(entry_id: str):
        ledger.delete_entry(entry_id)
        return jsonify({"ok": True})

    @app.put("/api/budget")
    def api_set_budget():
        data = payload()
        amount_cents = parse_amount_to_cents(data.get("amount"))
        ledger.set_budget(data.get("month"), amount_cents)
        return jsonify({"ok": True})

    @app.delete("/api/budget/<month>")
    def api_clear_budget(month: str):
        ledger.clear_budget(month)
        return jsonify({"ok": True})

    @app.post("/api/ai/parse")
    def api_ai_parse():
        if not ai_enabled:
            return (
                jsonify(
                    {
                        "error": "未配置模型：请设置 LLM_BASE_URL 和 LLM_MODEL，或使用手工记账",
                        "fallback": True,
                    }
                ),
                503,
            )
        data = payload()
        text = data.get("text")
        if not isinstance(text, str) or not text.strip():
            raise ValidationError("请先输入一句话")
        text = text.strip()
        if len(text) > MAX_RAW_SENTENCE_LEN:
            raise ValidationError(f"一句话不能超过 {MAX_RAW_SENTENCE_LEN} 个字符")

        context = {
            "today": ledger.today().isoformat(),
            "expense_categories": list(CATEGORIES["expense"]),
            "income_categories": list(CATEGORIES["income"]),
        }
        try:
            raw = parse_with_llm(text, context)
        except LLMNotConfigured as exc:
            return jsonify({"error": str(exc), "fallback": True}), 503
        except LLMError as exc:
            return jsonify({"error": str(exc), "fallback": True}), 502
        try:
            draft = ledger.ai_draft(text, raw)
        except LedgerError as exc:
            return jsonify({"error": str(exc), "fallback": True}), 422
        return jsonify({"draft": draft})

    return app


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    app = create_app()
    app.run(host="127.0.0.1", port=port, debug=False)
