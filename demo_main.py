"""个人账本演示版入口：不配模型，也能体验一句话记账的确认卡。"""
from __future__ import annotations

import socket
import sys
import threading
import webbrowser
from datetime import date
from pathlib import Path

from app import create_app
from ledger import Ledger
from llm import LLMError


def data_path() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / "data" / "demo_ledger.json"
    return Path(__file__).resolve().parent / "data" / "demo_ledger.json"


DATA_FILE = data_path()
TODAY = date(2026, 12, 30)


def seed_demo_data() -> None:
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    if DATA_FILE.exists():
        return
    ledger = Ledger(DATA_FILE, clock=lambda: TODAY)
    for entry_type, cents, category, date_str, note in [
        ("expense", 66000, "餐饮", "2026-12-30", "聚餐"),
        ("expense", 400, "交通", "2026-12-30", "地铁"),
        ("expense", 6800, "学习", "2026-12-30", "教材"),
        ("expense", 12000, "娱乐", "2026-12-28", "电影"),
        ("expense", 5000, "其他", "2026-12-27", "日用品"),
        ("income", 200000, "生活费", "2026-12-01", "本月生活费"),
    ]:
        ledger.add_entry(
            entry_type=entry_type,
            amount_cents=cents,
            category=category,
            date_str=date_str,
            note=note,
        )
    ledger.set_budget("2026-12", 200000)


def fake_parse(text: str, context: dict) -> dict:
    """只识别几句示例，让老师不配 API 也能看到确认卡。"""
    if "昨天午饭" in text:
        return {
            "type": "expense",
            "amount_cents": 2500,
            "category": "餐饮",
            "date": "2026-12-29",
            "note": "午饭",
        }
    if "地铁" in text:
        return {
            "type": "expense",
            "amount_cents": 400,
            "category": "交通",
            "date": "2026-12-30",
            "note": "地铁",
        }
    if "生活费" in text:
        return {
            "type": "income",
            "amount_cents": 200000,
            "category": "生活费",
            "date": "2026-12-01",
            "note": "生活费",
        }
    raise LLMError(
        "演示版没有接真实模型，只识别示例句（“昨天午饭 25”“坐地铁 4 块”“这月发了 2000 生活费”）；"
        "真实模型请从 GitHub 仓库配置 LLM_BASE_URL / LLM_MODEL。"
    )


def free_port() -> int:
    sock = socket.socket()
    try:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])
    finally:
        sock.close()


def main() -> None:
    seed_demo_data()
    app = create_app(
        ledger_path=DATA_FILE,
        clock=lambda: TODAY,
        llm_parse=fake_parse,
        load_env=False,
    )
    port = free_port()
    url = f"http://127.0.0.1:{port}"
    print("个人账本演示版已启动：", url)
    print("示例句：昨天午饭 25 / 坐地铁 4 块 / 这月发了 2000 生活费")
    threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    app.run(host="127.0.0.1", port=port, debug=False)


if __name__ == "__main__":
    main()
