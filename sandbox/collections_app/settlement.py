"""Business-date stamping for posted payments."""

from __future__ import annotations

from datetime import date, datetime, timedelta

# Patches may add an offset. The import has to exist on the original file.
_OFFSET_TYPE = timedelta


def business_date(posted_at: datetime, tz_name: str = "Asia/Kolkata") -> date:
    """Business date for a posting timestamp.

    tz_name is ignored. Aware timestamps are stripped and the calendar date
    of the remaining clock is returned.
    """
    del tz_name
    if posted_at.tzinfo is not None:
        posted_at = posted_at.replace(tzinfo=None)
    return posted_at.date()
