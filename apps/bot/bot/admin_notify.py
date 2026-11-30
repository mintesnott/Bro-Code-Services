"""Deliver assigned paid-order notifications and broadcast payment-review alerts."""
from __future__ import annotations

import logging
import time

from aiogram.exceptions import TelegramAPIError

from bot import keyboards as kb
from bot.admin_text import parse_ids, render_admin_card, render_review_alert
from bot.api import BackendError
from bot.visual import custom_emoji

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
        except TelegramAPIError as exc:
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
            except BackendError as ack_exc:
                log.warning(
                    "Could not record failed outbox delivery %s: %s",
                    outbox_id,
                    type(ack_exc).__name__,
                )
            continue

        try:
            await backend.acknowledge_admin_outbox_sent(outbox_id, lease_token)
        except BackendError as exc:
            # Do not mark it failed: Telegram may already have accepted the message.
            # The backend lease will expire and may cause a duplicate delivery.
            log.warning(
                "Message sent but outbox acknowledgement failed for %s: %s",
                outbox_id,
                type(exc).__name__,
            )


async def deliver_campaign_event_outbox(bot, backend, settings) -> None:
    """Broadcast durable campaign events to all configured administrators."""
    try:
        claimed = await backend.claim_campaign_event_outbox(limit=20)
    except BackendError as exc:
        log.warning("Could not claim campaign event outbox: %s", exc.code or exc.status)
        return

    admin_ids = parse_ids(settings.ADMIN_IDS)

    for item in claimed:
        outbox_id = item["outbox_id"]
        lease_token = item["lease_token"]
        campaign = item["campaign"]
        event_type = item["event_type"]

        if event_type == "REWARDS_EXHAUSTED":
            message = (
                f"{custom_emoji('campaign_complete')} Campaign rewards fully allocated\n\n"
                f"Campaign: {campaign['name']}\n"
                f"Type: {campaign['campaign_type']}\n"
                f"Reward limit: {campaign['max_winners']}\n\n"
                "The campaign has been automatically deactivated. "
                "Existing winners' claims are preserved."
            )
        else:
            message = (
                "Campaign event\n\n"
                f"Campaign: {campaign['name']}\n"
                f"Event: {event_type}"
            )

        if not admin_ids:
            error = "No administrator Telegram IDs are configured"
            log.warning("%s; campaign event %s will be retried", error, outbox_id)
            try:
                await backend.fail_campaign_event_outbox(outbox_id, lease_token, error)
            except BackendError as exc:
                log.warning("Could not record campaign event failure %s: %s", outbox_id, type(exc).__name__)
            continue

        failures = []
        for admin_id in admin_ids:
            try:
                await bot.send_message(admin_id, message)
            except TelegramAPIError as exc:
                failures.append(f"admin {admin_id}: {type(exc).__name__}")
                log.warning(
                    "Campaign event %s delivery failed for admin %s: %s",
                    outbox_id, admin_id, type(exc).__name__,
                )

        if failures:
            try:
                await backend.fail_campaign_event_outbox(
                    outbox_id, lease_token, "; ".join(failures)
                )
            except BackendError as exc:
                log.warning("Could not record campaign event failure %s: %s", outbox_id, type(exc).__name__)
            continue

        try:
            await backend.acknowledge_campaign_event_sent(outbox_id, lease_token)
        except BackendError as exc:
            log.warning(
                "Campaign event sent but acknowledgement failed for %s: %s",
                outbox_id, type(exc).__name__,
            )


async def deliver_reward_delivery_outbox(bot, backend, settings) -> None:
    """Broadcast pending manual reward-delivery tasks to configured admins."""
    try:
        claimed = await backend.claim_reward_delivery_outbox(limit=20)
    except BackendError as exc:
        log.warning(
            "Could not claim reward delivery outbox: %s", exc.code or exc.status
        )
        return

    admin_ids = parse_ids(settings.ADMIN_IDS)

    for item in claimed:
        outbox_id = item["outbox_id"]
        lease_token = item["lease_token"]
        campaign = item["campaign"]
        delivery = item["delivery"]
        customer = delivery.get("customer") or {}
        username = customer.get("telegram_username")
        telegram_id = customer.get("telegram_id")
        customer_label = customer.get("full_name") or "Unknown customer"
        if username:
            customer_label += f" (@{username.lstrip('@')})"

        message = (
            "Manual reward delivery needs attention\n\n"
            f"Campaign: {campaign['name']}\n"
            f"Reward: {delivery['product_name']} × {delivery['quantity']}\n"
            f"Customer: {customer_label}\n"
            f"Telegram ID: {telegram_id or 'Unavailable'}\n"
            f"Claim ID: {item['claim_id']}\n\n"
            "Open the admin reward-deliveries page to complete and confirm delivery."
        )

        if not admin_ids:
            error = "No administrator Telegram IDs are configured"
            log.warning("%s; reward delivery %s will be retried", error, outbox_id)
            try:
                await backend.fail_reward_delivery_outbox(
                    outbox_id, lease_token, error
                )
            except BackendError as exc:
                log.warning(
                    "Could not record reward delivery failure %s: %s",
                    outbox_id, type(exc).__name__,
                )
            continue

        failures = []
        for admin_id in admin_ids:
            try:
                await bot.send_message(admin_id, message)
            except TelegramAPIError as exc:
                failures.append(f"admin {admin_id}: {type(exc).__name__}")
                log.warning(
                    "Reward delivery alert %s failed for admin %s: %s",
                    outbox_id, admin_id, type(exc).__name__,
                )

        if failures:
            try:
                await backend.fail_reward_delivery_outbox(
                    outbox_id, lease_token, "; ".join(failures)
                )
            except BackendError as exc:
                log.warning(
                    "Could not record reward delivery failure %s: %s",
                    outbox_id, type(exc).__name__,
                )
            continue

        try:
            await backend.acknowledge_reward_delivery_sent(outbox_id, lease_token)
        except BackendError as exc:
            log.warning(
                "Reward delivery alert sent but acknowledgement failed for %s: %s",
                outbox_id, type(exc).__name__,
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
        except TelegramAPIError as exc:
            log.warning(
                "Could not send review alert to admin %s: %s",
                admin_id,
                type(exc).__name__,
            )

    if sent:
        await store.mark(key)
