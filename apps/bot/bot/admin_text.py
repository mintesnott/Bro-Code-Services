"""Texts for the shop admins (who deliver the products by hand). Pure functions, easy to test."""
from __future__ import annotations

from bot.texts import HEADER, esc, money
from bot.visual import custom_emoji

STATUS_HEADERS = {
    "paid": f"{custom_emoji('payments')} <b>PAID — deliver this order</b>",
    "processing": f"{custom_emoji('processing')} <b>IN PROGRESS</b>",
    "completed": f"{custom_emoji('success')} <b>DELIVERED</b>",
}
VERIFICATION = {
    "auto": "verified automatically",
    "manual": "approved by an admin",
    "override": f"{custom_emoji('warning')} approved by admin override (no bank proof)",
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


def _input_icon(key: str) -> str:
    normalized = "".join(char for char in key.lower() if char.isalnum())
    if normalized in {"bep20", "bep20address", "bep20walletaddress", "bscaddress"}:
        return "bep20_address"
    if normalized in {"polygon", "polygonaddress", "polygonwalletaddress", "maticaddress"}:
        return "polygon_address"
    return "note"


def _payment(detail: dict) -> dict | None:
    payments = detail.get("payments") or []
    verified = [p for p in payments if p.get("status") == "verified"]
    return (verified or payments or [None])[-1]


def _customer_line(detail: dict) -> str:
    customer = detail["customer"]
    username = f"@{esc(customer['telegram_username'])}" if customer.get("telegram_username") else "no username"
    return f"{custom_emoji('profile')} Customer: {esc(customer['full_name'])} ({username}) · ID <code>{customer['telegram_id']}</code>"


def render_admin_card(detail: dict) -> str:
    """Render a clear delivery card with order, item, payment and customer sections."""
    status = detail["status"]
    status_header = STATUS_HEADERS.get(
        status, f"{custom_emoji('information')} <b>{esc(status)}</b>"
    )

    lines = [
        status_header,
        HEADER,
        "",
        f"{custom_emoji('receipt')} <b>ORDER DETAILS</b>",
        f"Order: <code>{esc(detail['order_number'])}</code>",
        "",
        f"{custom_emoji('products')} <b>ITEMS &amp; DELIVERY DETAILS</b>",
    ]

    items = detail.get("items") or []
    if not items:
        lines.append("No item details available.")
    else:
        for item in items:
            quantity = item.get("quantity", 1)
            product_line = f"• {esc(item['product_name'])}"
            if quantity != 1:
                product_line += f" × {quantity}"
            lines.append(product_line)

            for key, value in (item.get("customer_input") or {}).items():
                lines.append(
                    f"   {custom_emoji(_input_icon(str(key)))} "
                    f"{esc(_pretty(key))}: <code>{esc(value)}</code>"
                )

    lines.extend([
        "",
        f"{custom_emoji('payments')} <b>PAYMENT DETAILS</b>",
        (f"Amount: <b>{money(detail['total_amount'])} "
         f"{esc(detail.get('currency', 'ETB'))}</b>"),
    ])

    payment = _payment(detail)
    if payment:
        raw_method = payment.get("method") or "?"
        method = METHOD_NAMES.get(raw_method, raw_method)
        how = VERIFICATION.get(
            payment.get("verification_method") or "",
            payment.get("status") or "unknown",
        )
        lines.append(f"Method: {esc(method)}")
        lines.append(f"Verification: {esc(how)}")

        if payment.get("claimed_reference"):
            lines.append(
                f"Reference: <code>{esc(payment['claimed_reference'])}</code>"
            )
        if payment.get("admin_note"):
            lines.append(f"{custom_emoji('note')} Admin note: {esc(payment['admin_note'])}")

    lines.extend([
        "",
        f"{custom_emoji('profile')} <b>CUSTOMER DETAILS</b>",
        _customer_line(detail),
    ])

    return "\n".join(lines)


def render_review_alert(detail: dict) -> str:
    """Highlight the payment claim, its review reason and the next admin action."""
    payment = _payment(detail) or {}
    raw_method = payment.get("method") or "?"
    method = METHOD_NAMES.get(raw_method, raw_method)

    lines = [
        f"{custom_emoji('warning')} <b>Payment needs review</b>",
        HEADER,
        "",
        f"{custom_emoji('receipt')} Order: <code>{esc(detail['order_number'])}</code>",
        (f"{custom_emoji('money')} Expected amount: <b>{money(detail['total_amount'])} "
         f"{esc(detail.get('currency', 'ETB'))}</b>"),
        f"{custom_emoji('payments')} Payment method: {esc(method)}",
    ]

    if payment.get("claimed_reference"):
        lines.append(
            f"{custom_emoji('link')} Transaction reference: "
            f"<code>{esc(payment['claimed_reference'])}</code>"
        )

    if payment.get("review_reason"):
        lines.extend([
            "",
            f"{custom_emoji('information')} <b>Review reason</b>",
            esc(payment["review_reason"]),
        ])

    lines.extend([
        "",
        f"{custom_emoji('profile')} <b>CUSTOMER</b>",
        _customer_line(detail),
        "",
        f"{custom_emoji('arrow_right')} Open <b>Payments</b> in the admin portal and review this claim.",
    ])

    return "\n".join(lines)
