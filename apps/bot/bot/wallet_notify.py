"""Deliver durable wallet deposit verification notifications."""
from __future__ import annotations

import logging
from html import escape

from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError

from bot.api import BackendError
from bot.texts import money, t

log = logging.getLogger("bot.wallet_notify")


def _notification_message(item: dict, lang: str) -> str:
    deposit = item["deposit"]
    customer = item["customer"]
    amount = escape(money(deposit["amount"]))
    currency = escape(str(deposit.get("currency") or "ETB"))
    method = escape(str(deposit.get("method") or ""))
    reference = escape(str(deposit.get("claimed_reference") or "—"))
    event_type = item["event_type"]

    if event_type == "customer_verified":
        return t(
            lang,
            "wallet_deposit_verified_notification",
            amount=amount,
            currency=currency,
            method=method,
            reference=reference,
        )

    if event_type == "customer_rejected":
        return t(
            lang,
            "wallet_deposit_rejected_notification",
            amount=amount,
            currency=currency,
            method=method,
            reference=reference,
        )

    if event_type == "admin_manually_approved":
        return t(
            lang,
            "wallet_deposit_admin_approved_notification",
            customer=escape(str(customer.get("full_name") or "Unknown")),
            telegram_id=escape(str(customer.get("telegram_id") or "—")),
            amount=amount,
            currency=currency,
            method=method,
            reference=reference,
            verification=escape(
                str(deposit.get("verification_method") or "manual")
            ),
        )

    raise ValueError(f"Unsupported wallet notification event: {event_type}")


async def deliver_outbox(bot, backend, store) -> None:
    """Claim and deliver a batch of wallet deposit notifications."""
    try:
        claimed = await backend.claim_wallet_deposit_notification_outbox(limit=20)
    except BackendError as exc:
        log.warning(
            "Could not claim wallet notification outbox: %s",
            exc.code or exc.status,
        )
        return
    except Exception as exc:  # noqa: BLE001 -- keep the outbox worker resilient to unexpected backend and delivery failures
        log.warning(
            "Could not claim wallet notification outbox: %s",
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
        except Exception as exc:  # noqa: BLE001 -- keep the outbox worker resilient to unexpected backend and delivery failures
            permanent = (
                isinstance(exc, TelegramBadRequest)
                and "chat not found" in str(exc).lower()
            )
            error = f"Telegram delivery failed: {type(exc).__name__}"
            log.warning(
                "Wallet notification %s failed for recipient %s: %s",
                outbox_id,
                recipient_id,
                type(exc).__name__,
            )
        else:
            try:
                await backend.acknowledge_wallet_deposit_notification_sent(
                    outbox_id, lease_token
                )
            except Exception as exc:  # noqa: BLE001 -- keep the outbox worker resilient to unexpected backend and delivery failures
                log.warning(
                    "Wallet notification %s sent but acknowledgement failed: %s",
                    outbox_id,
                    type(exc).__name__,
                )
            continue

        try:
            await backend.fail_wallet_deposit_notification_outbox(
                outbox_id,
                lease_token,
                error,
                permanent=permanent,
            )
        except Exception as ack_exc:  # noqa: BLE001 -- a failed acknowledgement must not stop the remaining batch
            log.warning(
                "Could not record wallet notification failure %s: %s",
                outbox_id,
                type(ack_exc).__name__,
            )
