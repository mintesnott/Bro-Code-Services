"""Deliver durable new-product and back-in-stock notifications."""
from __future__ import annotations

import logging
from decimal import Decimal
from html import escape

from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from bot.api import BackendError
from bot.product_description import render_product_description
from bot.texts import money, t
from bot.visual import (
    button_icon,
    button_text,
    custom_emoji,
    format_product_name,
    visual_key_for_name,
)

log = logging.getLogger("bot.product_notify")


def _notification_message(item: dict, lang: str) -> tuple[str, InlineKeyboardMarkup]:
    snapshot = item["product"]
    event_type = item["event_type"]

    product_id = str(snapshot["product_id"])
    name = format_product_name(snapshot.get("name") or "Product")
    description = render_product_description(snapshot.get("description"))
    is_usdt = snapshot.get("pricing_mode") == "usdt"
    if is_usdt:
        rate = money(snapshot.get("usdt_rate") or "0")
        price = escape(f"1 USDT = {rate}")
        currency = "ETB"
        balance = Decimal(str(snapshot.get("available_quantity") or "0"))
        quantity = f"{format(balance.normalize(), 'f')} USDT"
    else:
        price = escape(money(snapshot.get("price", "0")))
        currency = escape(str(snapshot.get("currency") or "ETB"))
        quantity = int(snapshot.get("available_quantity") or 0)

    icon_key = visual_key_for_name(snapshot.get("name"), default="products")
    icon = custom_emoji(icon_key)

    if event_type == "new_product":
        message_key = "product_notification_new"
        badge = custom_emoji("new")
    elif event_type == "back_in_stock":
        message_key = "product_notification_back_in_stock"
        badge = custom_emoji("notification")
    else:
        raise ValueError(f"Unsupported product notification event: {event_type}")

    message = t(
        lang,
        message_key,
        badge=badge,
        icon=icon,
        name=name,
        description=description,
        price=price,
        currency=currency,
        quantity=quantity,
    )

    rows = [
        [
            InlineKeyboardButton(
                text=button_text(t(lang, "btn_buy_now")),
                callback_data=f"buy:{product_id}",
                icon_custom_emoji_id=button_icon("cart"),
                style="primary",
            )
        ]
    ]
    if not is_usdt:
        rows.append(
            [
                InlineKeyboardButton(
                    text=button_text(t(lang, "btn_gift_product")),
                    callback_data=f"purchase:gift:{product_id}",
                    icon_custom_emoji_id=button_icon("gift_product"),
                    style="success",
                )
            ]
        )
    rows.append(
        [
            InlineKeyboardButton(
                text=button_text(t(lang, "btn_menu")),
                callback_data="menu:home",
                icon_custom_emoji_id=button_icon("navigation"),
            )
        ]
    )
    keyboard = InlineKeyboardMarkup(inline_keyboard=rows)
    return message, keyboard


async def deliver_outbox(bot, backend, store) -> None:
    """Claim and deliver a batch of customer product notifications."""
    try:
        claimed = await backend.claim_product_notification_outbox(limit=20)
    except BackendError as exc:
        log.warning("Could not claim product notification outbox: %s", exc.code or exc.status)
        return
    except Exception as exc:  # noqa: BLE001 -- keep the outbox worker resilient to unexpected backend and delivery failures
        log.warning("Could not claim product notification outbox: %s", type(exc).__name__)
        return

    for item in claimed:
        outbox_id = item["outbox_id"]
        lease_token = item["lease_token"]
        customer_id = item["customer_telegram_id"]

        try:
            lang = await store.get_lang(customer_id) or "en"
            message, keyboard = _notification_message(item, lang)
            await bot.send_message(
                chat_id=customer_id,
                text=message,
                reply_markup=keyboard,
                parse_mode="HTML",
            )
        except TelegramForbiddenError as exc:
            # The customer has blocked the bot. Retrying cannot succeed.
            try:
                await backend.fail_product_notification_outbox(
                    outbox_id,
                    lease_token,
                    f"Telegram delivery forbidden: {type(exc).__name__}",
                    permanent=True,
                )
            except Exception as ack_exc:  # noqa: BLE001 -- a failed acknowledgement must not stop the remaining batch
                log.warning(
                    "Could not record permanent product notification failure %s: %s",
                    outbox_id,
                    type(ack_exc).__name__,
                )
            continue
        except Exception as exc:  # noqa: BLE001 -- keep the outbox worker resilient to unexpected backend and delivery failures
            # A private chat is unavailable until the customer starts this bot.
            # Retrying "chat not found" cannot make that happen.
            permanent = (
                isinstance(exc, TelegramBadRequest)
                and "chat not found" in str(exc).lower()
            )
            log.warning(
                "Product notification delivery failed for outbox %s "
                "(customer %s): %s: %s (permanent=%s)",
                outbox_id,
                customer_id,
                type(exc).__name__,
                str(exc),
                permanent,
            )
            try:
                await backend.fail_product_notification_outbox(
                    outbox_id,
                    lease_token,
                    f"Telegram delivery failed: {type(exc).__name__}",
                    permanent=permanent,
                )
            except Exception as ack_exc:  # noqa: BLE001 -- a failed acknowledgement must not stop the remaining batch
                log.warning(
                    "Could not record product notification retry %s: %s",
                    outbox_id,
                    type(ack_exc).__name__,
                )
            continue

        try:
            await backend.acknowledge_product_notification_sent(
                outbox_id, lease_token
            )
        except Exception as exc:  # noqa: BLE001 -- keep the outbox worker resilient to unexpected backend and delivery failures
            # Telegram may already have accepted the message. Let the lease expire.
            log.warning(
                "Message sent but product notification acknowledgement failed for %s: %s",
                outbox_id,
                type(exc).__name__,
            )
