import sqlite3
import sys
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from collections_app.dashboard import collection_total
from collections_app.dialer import call_allowed
from collections_app.settlement import business_date

SEED = ROOT / "data" / "seed.sql"
CONFIG = {
    "calling_window_start": "09:00",
    "calling_window_end": "19:00",
}


def _conn():
    conn = sqlite3.connect(":memory:")
    conn.executescript(SEED.read_text())
    return conn


def test_dashboard_total_is_planted_double_count():
    assert collection_total(_conn(), "2026-03-31") == 2800.00


def test_business_date_uses_utc_calendar_day():
    posted = datetime(2026, 3, 15, 19, 0, tzinfo=timezone.utc)
    assert business_date(posted, "Asia/Kolkata") == date(2026, 3, 15)


def test_dialer_blocks_at_1905():
    allowed, reason = call_allowed(datetime(2026, 3, 2, 19, 5), CONFIG)
    assert allowed is False
    assert "09:00-19:00" in reason
