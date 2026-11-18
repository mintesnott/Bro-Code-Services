"""Decides WHICH message a customer gets when an order changes. Pure logic, easy to test."""
from __future__ import annotations

TERMINAL = {"completed", "cancelled", "expired", "refunded"}

_STATUS_MESSAGES = {
    "paid": "n_paid",
    "processing": "n_processing",
    "completed": "n_completed",
    "cancelled": "n_cancelled",
    "expired": "n_expired",
    "refunded": "n_refunded",
}


def state_key(status: str, payment_status: str | None) -> str:
    return f"{status}|{payment_status or ''}"


def _split(key: str | None) -> tuple[str, str]:
    status, _, payment = (key or "|").partition("|")
    return status, payment


def change_message_key(old_key: str | None, status: str, payment_status: str | None) -> str | None:
    """Text key to send for a change from old_key to (status, payment_status); None = say nothing."""
    old_status, old_payment = _split(old_key)
    new_payment = payment_status or ""

    if new_payment == "rejected" and old_payment != "rejected":
        return "n_rejected"

    if status != old_status and status in _STATUS_MESSAGES:
        return _STATUS_MESSAGES[status]
    if new_payment != old_payment:
        if new_payment == "needs_review":
            return "n_review"
        if new_payment == "rejected":
            return "n_rejected"
    return None
