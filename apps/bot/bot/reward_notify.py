"""Deliver durable customer reward notifications."""
from __future__ import annotations

import logging
from html import escape

from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError

from bot.api import BackendError
from bot.texts import t

log = logging.getLogger("bot.reward_notify")


def _notification_message(item: dict, lang: str) -> str:
    payload = item["payload"]
    campaign_name = escape(str(payload.get("campaign_name") or "Reward"))
    product_name = escape(str(payload.get("product_name") or "—"))
    event_type = item["event_type"]

    if event_type == "personal_gift_assigned":
        return t(
            lang,
            "personal_gift_assigned_notification",
            campaign_name=campaign_name,
            reward_type=escape(str(payload.get("reward_type") or "")),
            reward_value=escape(str(payload.get("reward_value") or "")),
            currency=escape(str(payload.get("currency") or "ETB")),
            product_name=product_name,
        )

    if event_type == "reward_delivery_completed":
        return t(
            lang,
            "reward_delivery_completed_notification",
            campaign_name=campaign_name,
            product_name=product_name,
        )

    if event_type in {"referral_reward_issued", "milestone_reward_issued"}:
        prefix = "milestone" if event_type == "milestone_reward_issued" else "referral"
        notification_key = (
            f"{prefix}_reward_delivery_notification"
            if payload.get("delivery_pending")
            else f"{prefix}_reward_wallet_notification"
        )
        return t(
            lang,
            notification_key,
            campaign_name=campaign_name,
            reward_value=escape(str(payload.get("reward_value") or "")),
            currency=escape(str(payload.get("currency") or "ETB")),
            product_name=product_name,
        )

    raise ValueError(f"Unsupported reward notification event: {event_type}")


async def deliver_outbox(bot, backend, store) -> None:
    """Claim and deliver a batch of customer reward notifications."""
    try:
        claimed = await backend.claim_reward_customer_notification_outbox(
            limit=20
        )
    except BackendError as exc:
        log.warning(
            "Could not claim reward notification outbox: %s",
            exc.code or exc.status,
        )
        return
    except Exception as exc:  # noqa: BLE001
        log.warning(
            "Could not claim reward notification outbox: %s",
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
        except ValueError as exc:
            permanent = True
            error = str(exc)
        except Exception as exc:  # noqa: BLE001
            permanent = (
                isinstance(exc, TelegramBadRequest)
                and "chat not found" in str(exc).lower()
            )
            error = f"Telegram delivery failed: {type(exc).__name__}"
            log.warning(
                "Reward notification %s failed for recipient %s: %s",
                outbox_id,
                recipient_id,
                type(exc).__name__,
            )
        else:
            try:
                await backend.acknowledge_reward_customer_notification_sent(
                    outbox_id, lease_token
                )
            except Exception as exc:  # noqa: BLE001
                log.warning(
                    "Reward notification %s sent but acknowledgement failed: %s",
                    outbox_id,
                    type(exc).__name__,
                )
            continue

        try:
            await backend.fail_reward_customer_notification_outbox(
                outbox_id,
                lease_token,
                error,
                permanent=permanent,
            )
        except Exception as ack_exc:  # noqa: BLE001
            log.warning(
                "Could not record reward notification failure %s: %s",
                outbox_id,
                type(ack_exc).__name__,
            )
