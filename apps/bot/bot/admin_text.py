"""Texts for the shop admins (who deliver the products by hand). Pure functions, easy to test."""
from __future__ import annotations

from bot.texts import HEADER, esc, money

STATUS_HEADERS = {
    "paid": "💰 <b>PAID — deliver this order</b>",
    "processing": "🛠 <b>IN PROGRESS</b>",
    "completed": "✅ <b>DELIVERED</b>",
}
VERIFICATION = {
    "auto": "verified automatically",
    "manual": "approved by an admin",
    "override": "⚠️ approved by admin override (no bank proof)",
}
METHOD_NAMES = {"telebirr": "Telebirr", "cbe_birr": "CBE Birr", "bank_transfer": "CBE Bank"}


def parse_ids(raw: str | None) -> set[int]:
    """Parse comma-separated positive Telegram IDs; reject invalid configurations."""
    value = (raw or "").strip()
    if not value:
        return set()

    parts = [part.strip() for part in value.split(",")]
    if any(not part or not part.isdecimal() for part in parts):
        return set()

    ids = [int(part) for part in parts]
    if any(admin_id <= 0 for admin_id in ids) or len(ids) != len(set(ids)):
        return set()

    return set(ids)


def _pretty(key: str) -> str:
    return key.replace("_", " ").capitalize()


def _payment(detail: dict) -> dict | None:
    payments = detail.get("payments") or []
    verified = [p for p in payments if p.get("status") == "verified"]
    return (verified or payments or [None])[-1]


def _customer_line(detail: dict) -> str:
    customer = detail["customer"]
    username = f"@{esc(customer['telegram_username'])}" if customer.get("telegram_username") else "no username"
    return f"👤 Customer: {esc(customer['full_name'])} ({username}) · ID <code>{customer['telegram_id']}</code>"


def render_admin_card(detail: dict) -> str:
    """Everything an admin needs to deliver the order: what, to whom/where, how much, how it was verified."""
    lines = [STATUS_HEADERS.get(detail["status"], f"📌 <b>{esc(detail['status'])}</b>"), HEADER]
    lines.append(f"🧾 Order: <code>{esc(detail['order_number'])}</code>")
    for item in detail["items"]:
        quantity = item.get("quantity", 1)
        lines.append(f"📦 {esc(item['product_name'])}" + (f" × {quantity}" if quantity != 1 else ""))
        for key, value in (item.get("customer_input") or {}).items():
            lines.append(f"    ▸ {esc(_pretty(key))}: <code>{esc(value)}</code>")
    lines.append(f"💵 Amount: <b>{money(detail['total_amount'])} {esc(detail.get('currency', 'ETB'))}</b>")

    payment = _payment(detail)
    if payment:
        method = METHOD_NAMES.get(payment["method"], payment["method"])
        how = VERIFICATION.get(payment.get("verification_method") or "", payment["status"])
        lines.append(f"💳 Paid via {esc(method)} · {how}")
        if payment.get("claimed_reference"):
            lines.append(f"🔗 Ref: <code>{esc(payment['claimed_reference'])}</code>")
        if payment.get("admin_note"):
            lines.append(f"📝 Admin note: {esc(payment['admin_note'])}")
    lines.append(_customer_line(detail))
    return "\n".join(lines)


def render_review_alert(detail: dict) -> str:
    payment = _payment(detail) or {}
    method = METHOD_NAMES.get(payment.get("method"), payment.get("method") or "?")
    lines = [
        "⚠️ <b>Payment needs review</b>",
        HEADER,
        f"🧾 Order: <code>{esc(detail['order_number'])}</code>",
        f"💵 Expected: <b>{money(detail['total_amount'])} {esc(detail.get('currency', 'ETB'))}</b> via {esc(method)}",
    ]
    if payment.get("claimed_reference"):
        lines.append(f"🔗 Ref: <code>{esc(payment['claimed_reference'])}</code>")
    if payment.get("review_reason"):
        lines.append(f"❓ Reason: {esc(payment['review_reason'])}")
    lines += [_customer_line(detail), "", "Approve or reject it in the admin API (Payments → needs_review)."]
    return "\n".join(lines)
