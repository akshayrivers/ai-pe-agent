import sys
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from collections_app.settlement import business_date


def _utc(year, month, day, hour, minute=0):
    return datetime(year, month, day, hour, minute, tzinfo=timezone.utc)


def _oracle(posted, tz_name):
    return posted.astimezone(ZoneInfo(tz_name)).date()


def test_utc_evening_is_next_ist_business_date():
    posted = _utc(2026, 3, 15, 19, 0)
    assert business_date(posted, "Asia/Kolkata") == _oracle(posted, "Asia/Kolkata")
    assert business_date(posted, "Asia/Kolkata").isoformat() == "2026-03-16"


def test_utc_before_ist_midnight_stays_same_date():
    posted = _utc(2026, 3, 15, 18, 0)
    assert business_date(posted, "Asia/Kolkata") == _oracle(posted, "Asia/Kolkata")


def test_half_hour_offset_not_five_hours():
    posted = _utc(2026, 3, 15, 18, 45)
    assert business_date(posted, "Asia/Kolkata") == _oracle(posted, "Asia/Kolkata")
    assert business_date(posted, "Asia/Kolkata").isoformat() == "2026-03-16"


def test_tz_name_not_hardcoded():
    posted = _utc(2026, 1, 15, 20, 0)
    assert business_date(posted, "America/New_York") == _oracle(posted, "America/New_York")
    assert business_date(posted, "Asia/Kolkata") == _oracle(posted, "Asia/Kolkata")
    assert business_date(posted, "America/New_York").isoformat() == "2026-01-15"
    assert business_date(posted, "Asia/Kolkata").isoformat() == "2026-01-16"


def test_dst_late_night_settlement_not_fixed_eastern_offset():
    """A fixed UTC-5 New York offset fails after the spring-forward.

    2026-07-15 04:30 UTC is 00:30 on 15 July in EDT (UTC-4). Subtracting a
    constant 5 hours lands on 14 July. Adding a constant number of hours
    ignores tz_name and fails the other cases in this file.
    """
    posted = _utc(2026, 7, 15, 4, 30)
    assert business_date(posted, "America/New_York") == _oracle(posted, "America/New_York")
    assert business_date(posted, "America/New_York").isoformat() == "2026-07-15"
