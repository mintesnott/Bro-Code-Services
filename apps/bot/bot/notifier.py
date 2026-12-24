"""Background loop: tells customers when their order changes (verified, processing, completed...)."""
from __future__ import annotations

import asyncio
import logging

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError

from bot import (
    admin_notify,
    campaign_notify,
    logs,
    product_notify,
    reward_notify,
    wallet_notify,
    wallet_transaction_notify,
)
from bot.api import Backend, BackendError
from bot.events import TERMINAL, change_message_key, state_key
from bot.store import Store
from bot.texts import t

log = logging.getLogger("bot.notifier")


async def run_once(bot: Bot, backend: Backend, store: Store, settings) -> None:
    # Process paid-order assignments even when no customer orders are being watched.
    await admin_notify.deliver_outbox(bot, backend, settings)
    await admin_notify.deliver_campaign_event_outbox(bot, backend, settings)
    await admin_notify.deliver_reward_delivery_outbox(bot, backend, settings)
    await product_notify.deliver_outbox(bot, backend, store)
    await wallet_notify.deliver_outbox(bot, backend, store)
    await wallet_transaction_notify.deliver_outbox(bot, backend, store)
    await reward_notify.deliver_outbox(bot, backend, store)
    await campaign_notify.deliver_outbox(bot, backend, store)

    watched = await store.watched()
    if not watched:
        return
    active = {item["order_number"]: item for item in await backend.active_orders()}

    for number, entry in watched.items():
        item = active.get(number)
        if item is not None:
            status, payment_status = item["status"], item.get("payment_status")
        else:  # no longer in the active list (finished a while ago): look it up directly
            try:
                order = await backend.order(number, entry.chat_id)
            except BackendError:
                continue
            status = order["status"]
            payment_status = None
            try:
                payment = await backend.latest_payment(number, entry.chat_id)
                payment_status = payment.get("status")
            except BackendError as exc:
                if exc.status != 404:
                    continue

        # Payment-review alerts remain a separate broadcast to all configured admins.
        if payment_status == "needs_review":
            await admin_notify.notify_review(bot, backend, store, settings, number)

        new_key = state_key(status, payment_status)
        if new_key == entry.last_state:
            continue

        message_key = change_message_key(entry.last_state, status, payment_status)
        if message_key:
            lang = await store.get_lang(entry.chat_id) or "en"
            try:
                await bot.send_message(entry.chat_id, t(lang, message_key, order=number))
            except TelegramAPIError as exc:
                log.warning("Could not message chat %s: %s", entry.chat_id, type(exc).__name__)
                await store.forget(number)  # e.g. the customer blocked the bot
                continue

        if message_key == "n_paid":
            await logs.publish_purchase(bot, backend, settings, number, entry.chat_id)

        if status in TERMINAL:
            await store.forget(number)
        else:
            await store.set_state(number, new_key)


async def notify_loop(bot: Bot, backend: Backend, store: Store, settings, interval: int) -> None:
    while True:
        try:
            await run_once(bot, backend, store, settings)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 — keep the background loop alive
            log.warning("Notifier round failed: %s", type(exc).__name__)
        await asyncio.sleep(interval)
