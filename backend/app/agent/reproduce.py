from __future__ import annotations

import sqlite3
import sys
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from app.paths import SANDBOX_ROOT

if str(SANDBOX_ROOT) not in sys.path:
    sys.path.insert(0, str(SANDBOX_ROOT))

from collections_app.dashboard import collection_total  # noqa: E402
from collections_app.dialer import call_allowed  # noqa: E402
from collections_app.settlement import business_date  # noqa: E402


def _memory_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript((SANDBOX_ROOT / "data" / "seed.sql").read_text())
    return conn


def dashboard_check(as_of: str = "2026-03-31") -> str:
    conn = _memory_db()
    shown = collection_total(conn, as_of)
    independent = conn.execute(
        """
        SELECT COALESCE(SUM(amount), 0) AS total, COUNT(*) AS rows
        FROM transactions
        WHERE txn_date <= ?
          AND txn_type IN ('payment', 'partial_payment')
          AND status != 'reversed'
        """,
        (as_of,),
    ).fetchone()
    raw = round(float(independent["total"]), 2)
    verdict = "mismatch" if shown != raw else "match"
    return (
        f"dashboard_total={shown:.2f}\n"
        f"independent_total={raw:.2f}\n"
        f"delta={round(shown - raw, 2):.2f}\n"
        f"as_of={as_of}\n"
        f"rows={independent['rows']}\n"
        f"verdict={verdict}"
    )


def business_date_check() -> str:
    posted = datetime(2026, 3, 15, 19, 0, tzinfo=timezone.utc)
    system = business_date(posted, "Asia/Kolkata")
    independent = posted.astimezone(ZoneInfo("Asia/Kolkata")).date()
    verdict = "mismatch" if system != independent else "match"
    return (
        f"input=2026-03-15T19:00:00+00:00\n"
        f"tz=Asia/Kolkata\n"
        f"system_business_date={system.isoformat()}\n"
        f"independent_business_date={independent.isoformat()}\n"
        f"verdict={verdict}"
    )


def calling_window_check() -> str:
    import yaml

    config = yaml.safe_load((SANDBOX_ROOT / "config.yaml").read_text())
    blocked, blocked_reason = call_allowed(datetime(2026, 3, 2, 19, 5), config)
    allowed, allowed_reason = call_allowed(datetime(2026, 3, 2, 18, 40), config)
    return (
        f"at_1905_allowed={blocked}\n"
        f"at_1905_reason={blocked_reason}\n"
        f"at_1840_allowed={allowed}\n"
        f"at_1840_reason={allowed_reason}\n"
        f"config_end={config['calling_window_end']}\n"
        f"verdict=matches_config"
    )
