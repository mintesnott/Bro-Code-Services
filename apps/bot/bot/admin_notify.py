"""Deliver assigned paid-order notifications and broadcast payment-review alerts."""
from __future__ import annotations

import logging
import time

from bot import keyboards as kb
from bot.admin_text import parse_ids, render_admin_card, render_review_alert
from bot.api import BackendError

log = logging.getLogger("bot.admin")
_last_attempt: dict[str, float] = {}


async def deliver_outbox(bot, backend, settings) -> None:
    """Deliver durable paid-order notifications only to their assigned admins."""
    try:
        claimed = await backend.claim_admin_outbox(limit=20)
    except BackendError as exc:
        log.warning("Could not claim admin outbox: %s", exc.code or exc.status)
        return

    for item in claimed:
        outbox_id = item["outbox_id"]
        lease_token = item["lease_token"]
        admin_id = item["assigned_admin_telegram_id"]
        detail = item["order"]

        try:
            markup = kb.admin_kb(
                detail["order_number"],
                detail["status"],
                detail["customer"].get("telegram_id"),
            )
            await bot.send_message(admin_id, render_admin_card(detail), reply_markup=markup)
        except Exception as exc:
            log.warning(
                "Paid-order notification failed for outbox %s (admin %s): %s",
                outbox_id,
                admin_id,
                type(exc).__name__,
            )
            try:
                await backend.fail_admin_outbox(
                    outbox_id,
                    lease_token,
                    f"Telegram delivery failed: {type(exc).__name__}",
                )
            except Exception as ack_exc:
                log.warning(
                    "Could not record failed outbox delivery %s: %s",
                    outbox_id,
                    type(ack_exc).__name__,
                )
            continue

        try:
            await backend.acknowledge_admin_outbox_sent(outbox_id, lease_token)
        except Exception as exc:
            # Do not mark it failed: Telegram may already have accepted the message.
            # The backend lease will expire and may cause a duplicate delivery.
            log.warning(
                "Message sent but outbox acknowledgement failed for %s: %s",
                outbox_id,
                type(exc).__name__,
            )


async def notify_review(bot, backend, store, settings, order_number: str) -> None:
    """Broadcast a payment-review alert to every configured admin."""
    ids = parse_ids(settings.ADMIN_IDS)
    key = f"review:{order_number}"

    if not ids or await store.seen(key):
        return

    now = time.monotonic()
    if now - _last_attempt.get(key, 0.0) < 60:
        return
    _last_attempt[key] = now

    # The review endpoint requires a configured admin identity.
    detail_admin_id = min(ids)
    try:
        detail = await backend.admin_review_order(order_number, detail_admin_id)
    except BackendError:
        return

    sent = 0
    for admin_id in ids:
        try:
            await bot.send_message(admin_id, render_review_alert(detail))
            sent += 1
        except Exception as exc:
            log.warning(
                "Could not send review alert to admin %s: %s",
                admin_id,
                type(exc).__name__,
            )

    if sent:
        await store.mark(key)
