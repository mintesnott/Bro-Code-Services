"""Deliver durable wallet ledger transaction notifications."""
from __future__ import annotations

import logging
from html import escape

from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError

from bot.api import BackendError
from bot.texts import money, t

log = logging.getLogger("bot.wallet_transaction_notify")


def _notification_message(item: dict, lang: str) -> str:
    transaction = item["transaction"]
    amount = escape(money(transaction["amount"]))
    currency = escape(str(transaction.get("currency") or "ETB"))
    balance = escape(money(transaction["balance_after"]))
    event_type = item["event_type"]

    if event_type == "wallet_debited":
        key = "wallet_transaction_debited_notification"
    elif event_type == "wallet_refunded":
        key = "wallet_transaction_refunded_notification"
    else:
        raise ValueError(
            f"Unsupported wallet transaction notification event: {event_type}"
        )

    return t(
        lang,
        key,
        amount=amount,
        currency=currency,
        balance=balance,
    )


async def deliver_outbox(bot, backend, store) -> None:
    """Claim and deliver a batch of wallet transaction notifications."""
    try:
        claimed = await backend.claim_wallet_transaction_notification_outbox(
            limit=20
        )
    except BackendError as exc:
        log.warning(
            "Could not claim wallet transaction notification outbox: %s",
            exc.code or exc.status,
        )
        return
    except Exception as exc:  # noqa: BLE001
        log.warning(
            "Could not claim wallet transaction notification outbox: %s",
            type(exc).__name__,
        )
        return

    for item in claimed:
        outbox_id = item["outbox_id"]
        lease_token = item["lease_token"]
        recipient_id = item["recipient_telegram_id"]

        try:
            lang = await store.get_lang(recipient_id) or "en"
            message = _notification_message(item, lang)
            await bot.send_message(
                chat_id=recipient_id,
                text=message,
                parse_mode="HTML",
            )
        except TelegramForbiddenError as exc:
            permanent = True
            error = f"Telegram delivery forbidden: {type(exc).__name__}"
        except Exception as exc:  # noqa: BLE001
            permanent = (
                isinstance(exc, TelegramBadRequest)
                and "chat not found" in str(exc).lower()
            )
            error = f"Telegram delivery failed: {type(exc).__name__}"
            log.warning(
                "Wallet transaction notification %s failed for recipient %s: %s",
                outbox_id,
                recipient_id,
                type(exc).__name__,
            )
        else:
            try:
                await backend.acknowledge_wallet_transaction_notification_sent(
                    outbox_id, lease_token
                )
            except Exception as exc:  # noqa: BLE001
                log.warning(
                    "Wallet transaction notification %s sent but acknowledgement failed: %s",
                    outbox_id,
                    type(exc).__name__,
                )
            continue

        try:
            await backend.fail_wallet_transaction_notification_outbox(
                outbox_id,
                lease_token,
                error,
                permanent=permanent,
            )
        except Exception as ack_exc:  # noqa: BLE001
            log.warning(
                "Could not record wallet transaction notification failure %s: %s",
                outbox_id,
                type(ack_exc).__name__,
            )
