"""Optional public activity channel ("New Pending Order!", "New Purchase!") with masked details."""
from __future__ import annotations

import html
import logging

log = logging.getLogger("bot.logs")


def mask(value) -> str:
    """455017456 -> 455***56. Short values are left alone."""
    text = str(value)
    return text if len(text) <= 5 else f"{text[:3]}***{text[-2:]}"


def channel_target(value: str) -> int | str | None:
    value = (value or "").strip()
    if not value:
        return None
    return int(value) if value.lstrip("-").isdigit() else value   # "-100123..." or "@channelname"


def log_message(kind: str, order: dict, telegram_id: int) -> str:
    items = order.get("items", [])
    product = ", ".join(i["product_name"] for i in items) or "—"
    quantity = sum(i.get("quantity", 1) for i in items) or 1
    head, status = (
        ("🧾 <b>New Pending Order!</b>", "⏳ Status: Pending Payment")
        if kind == "pending"
        else ("🎉 <b>New Purchase!</b>", "✅ Status: Paid")
    )
    try:
        total = f"{float(order['total_amount']):.2f}"
    except (TypeError, ValueError):
        total = str(order.get("total_amount"))
    return (
        f"{head}\n\n"
        f"📦 Product: {html.escape(product)}\n\n"
        f"👤 By: ({mask(telegram_id)})\n"
        f"🔖 Order: {mask(order['order_number'])}\n"
        f"🔢 QTY: {quantity}\n"
        f"💰 Total: {total} ETB\n\n"
        f"{status}"
    )


async def _send(bot, settings, text: str) -> None:
    target = channel_target(getattr(settings, "LOG_CHANNEL_ID", ""))
    if target is None:
        return
    try:
        await bot.send_message(target, text)
    except Exception as exc:  # noqa: BLE001 -- activity-channel logging must never break an order
        log.warning("Could not post to the activity channel: %s", type(exc).__name__)


async def publish_order(bot, settings, kind: str, order: dict, telegram_id: int) -> None:
    if channel_target(getattr(settings, "LOG_CHANNEL_ID", "")) is None:
        return
    await _send(bot, settings, log_message(kind, order, telegram_id))


async def publish_purchase(bot, backend, settings, order_number: str, telegram_id: int) -> None:
    if channel_target(getattr(settings, "LOG_CHANNEL_ID", "")) is None:
        return
    try:
        order = await backend.order(order_number, telegram_id)
    except Exception:  # noqa: BLE001 -- purchase logging is best-effort and must not affect checkout
        return
    await _send(bot, settings, log_message("purchase", order, telegram_id))
