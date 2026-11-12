"""Background loop: tells customers when their order changes (verified, processing, completed...)."""
from __future__ import annotations

import asyncio
import logging

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError

from bot.api import Backend, BackendError
from bot.events import TERMINAL, change_message_key, state_key
from bot.store import Store
from bot.texts import t

log = logging.getLogger("bot.notifier")


async def run_once(bot: Bot, backend: Backend, store: Store) -> None:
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
            status, payment_status = order["status"], None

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

        if status in TERMINAL:
            await store.forget(number)
        else:
            await store.set_state(number, new_key)


async def notify_loop(bot: Bot, backend: Backend, store: Store, interval: int) -> None:
    while True:
        try:
            await run_once(bot, backend, store)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # keep the loop alive whatever happens
            log.warning("Notifier round failed: %s", type(exc).__name__)
        await asyncio.sleep(interval)
