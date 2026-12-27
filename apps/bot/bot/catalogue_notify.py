"""Periodic broadcast of the currently available product catalogue."""

import asyncio
import logging

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from aiogram.types import BufferedInputFile

from bot.api import Backend
from bot import keyboards as kb
from bot.catalog_image import render_catalog_images
from bot.handlers import _available_product_groups
from bot.store import Store
from bot.visual import custom_emoji

log = logging.getLogger("bot.catalogue_notify")

INTERVAL_SECONDS = 12 * 60 * 60


async def run_once(bot: Bot, backend: Backend, store: Store) -> None:
    groups = await _available_product_groups(backend)
    if not groups:
        log.info("No available products; catalogue broadcast skipped")
        return

    product_count = sum(len(products) for _, products in groups)
    caption = (
        f"<b>{custom_emoji('available_products')} Available Products "
        f"(<u>{product_count}</u>)</b>\n\n"
        "Prices may change. Browse the shop for the latest prices and availability."
    )

    recipients = await backend.notification_recipients()
    rendered: dict[str, list[bytes]] = {}

    for chat_id in recipients:
        lang = await store.get_lang(chat_id) or "en"
        if lang not in rendered:
            rendered[lang] = render_catalog_images(groups, lang)

        pages = rendered[lang]
        for index, image_bytes in enumerate(pages, start=1):
            try:
                await bot.send_photo(
                    chat_id=chat_id,
                    photo=BufferedInputFile(
                        image_bytes,
                        filename=f"available-products-{index}.png",
                    ),
                    caption=caption,
                    reply_markup=kb.catalogue_broadcast_kb(lang),
                )
            except TelegramAPIError as exc:
                log.warning(
                    "Could not send catalogue to customer %s: %s",
                    chat_id,
                    type(exc).__name__,
                )
                break


async def catalogue_notify_loop(
    bot: Bot,
    backend: Backend,
    store: Store,
    interval: int = INTERVAL_SECONDS,
) -> None:
    while True:
        try:
            await run_once(bot, backend, store)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Available-products catalogue broadcast failed")

        await asyncio.sleep(interval)
