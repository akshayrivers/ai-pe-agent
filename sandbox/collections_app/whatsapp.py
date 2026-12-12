"""WhatsApp reminder delivery. Failures are intentional data, not a random outage."""

from __future__ import annotations


def delivery_result(template_status: str, vendor_code: int) -> tuple[str, str]:
    if template_status != "approved":
        return "dropped", "template not approved"
    if vendor_code != 200:
        return "failed", f"vendor {vendor_code}"
    return "sent", "ok"
