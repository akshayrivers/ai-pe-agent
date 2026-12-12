import sys
from datetime import datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from collections_app.dialer import call_allowed

CONFIG = yaml.safe_load((ROOT / "config.yaml").read_text())


def test_blocks_at_and_after_end():
    allowed, _ = call_allowed(datetime(2026, 3, 2, 19, 5), CONFIG)
    assert allowed is False
    allowed, _ = call_allowed(datetime(2026, 3, 2, 19, 0), CONFIG)
    assert allowed is False


def test_allows_during_window():
    allowed, reason = call_allowed(datetime(2026, 3, 2, 18, 40), CONFIG)
    assert allowed is True
    assert reason == "allowed"
