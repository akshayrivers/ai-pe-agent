import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from collections_app.dashboard import collection_total

SEED = ROOT / "data" / "seed.sql"


def test_dashboard_total_counts_partial_once_and_skips_reversed():
    conn = sqlite3.connect(":memory:")
    conn.executescript(SEED.read_text())
    assert collection_total(conn, "2026-03-31") == 1650.00
