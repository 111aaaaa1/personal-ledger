import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import create_app
from ledger import Ledger

TODAY = date(2026, 12, 30)


@pytest.fixture
def clock():
    return lambda: TODAY


@pytest.fixture
def ledger(tmp_path, clock):
    return Ledger(tmp_path / "ledger.json", clock=clock)


@pytest.fixture
def client(tmp_path, clock):
    app = create_app(
        ledger_path=tmp_path / "api-ledger.json",
        clock=clock,
        load_env=False,
    )
    app.config.update(TESTING=True)
    return app.test_client()
