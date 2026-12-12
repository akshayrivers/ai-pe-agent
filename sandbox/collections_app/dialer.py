"""Outbound dialer gate. This module follows config.yaml on purpose."""

from __future__ import annotations

from datetime import datetime, time


def _parse_hhmm(value: str) -> time:
    hour, minute = value.split(":")
    return time(int(hour), int(minute))


def diagnose_slowness(customer_ids: list[str]) -> dict:
    """Each customer is looked up on its own, so a long queue is slow.

    220 ms per id is the planted cost. It is not the calling-window check.
    """
    queue = max(len(customer_ids), 1)
    return {"connect_ms": 220 * queue, "queue_depth": queue, "cause": "per-customer lookup"}


def call_allowed(now: datetime, config: dict) -> tuple[bool, str]:
    start = _parse_hhmm(config["calling_window_start"])
    end = _parse_hhmm(config["calling_window_end"])
    wall = now.time().replace(second=0, microsecond=0)
    window = f"{config['calling_window_start']}-{config['calling_window_end']}"
    if wall < start or wall >= end:
        return False, f"blocked: outside calling window {window}"
    return True, "allowed"
