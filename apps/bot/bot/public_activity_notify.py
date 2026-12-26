"""Deliver sanitized public activity announcements to the configured Telegram group."""
from __future__ import annotations

import logging
from datetime import UTC, datetime
from html import escape

from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError

from bot.api import BackendError
from bot.logs import channel_target
from bot.visual import custom_emoji

log = logging.getLogger("bot.public_activity_notify")

EVENT_PRESENTATION = {
    "service_completed": ("success", "Service completed"),
    "deposit_submitted": ("pending", "Deposit submitted"),
    "deposit_approved": ("success", "Deposit approved"),
    "deposit_rejected": ("warning", "Deposit rejected"),
    "order_created": ("orders", "Order created"),
    "order_confirmed": ("success", "Order confirmed"),
    "order_cancelled": ("status_cancelled", "Order cancelled"),
    "payment_received": ("payments", "Payment received"),
    "payment_verification_failed": ("warning", "Payment verification failed"),
    "delivery_assigned": ("orders", "Delivery assigned"),
    "delivery_completed": ("success", "Delivery completed"),
    "customer_registered": ("new", "New customer registered"),
    "personal_gift_assigned": ("success", "Personal gift assigned"),
    "milestone_reward_awarded": ("success", "Milestone reward awarded"),
    "referral_reward_awarded": ("success", "Referral reward awarded"),
    "discount_redeemed": ("success", "Discount redeemed"),
}


def _timestamp_label(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Missing activity timestamp")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("Invalid activity timestamp") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")


def _activity_message(item: dict) -> str:
    payload = item.get("payload")
    if not isinstance(payload, dict):
        raise TypeError("Invalid activity payload")

    event_type = payload.get("event_type")
    presentation = EVENT_PRESENTATION.get(event_type)
    if presentation is None:
        raise ValueError("Unsupported public activity event")

    icon, title = presentation
    lines = [f"{custom_emoji(icon)} <b>{title}</b>", "\u2501" * 18]

    order_number = payload.get("order_number")
    if order_number is not None:
        lines.append(f"Order: <code>{escape(str(order_number))}</code>")

    product_names = payload.get("product_names")
    if product_names is not None:
        if not isinstance(product_names, list):
            raise ValueError("Invalid product list")
        names = [
            escape(name)
            for name in product_names
            if isinstance(name, str) and name.strip()
        ]
        if names:
            lines.append("Products: " + ", ".join(names))

    campaign_name = payload.get("campaign_name")
    if campaign_name:
        lines.append(f"Campaign: {escape(str(campaign_name))}")

    product_name = payload.get("product_name")
    if product_name:
        lines.append(f"Reward: {escape(str(product_name))}")

    masked_customer_name = payload.get("masked_customer_name")
    if masked_customer_name:
        lines.append(f"Customer: {escape(str(masked_customer_name))}")

    service_name = payload.get("service_name")
    if service_name:
        lines.append(f"Service: {escape(str(service_name))}")

    amount = payload.get("amount")
    currency = payload.get("currency")
    if amount is not None:
        amount_text = escape(str(amount))
        currency_text = escape(str(currency or ""))
        event_type = payload.get("event_type")
        reward_type = payload.get("reward_type")
        if event_type == "discount_redeemed":
            amount_label = "Discount applied"
        elif event_type in {"personal_gift_assigned", "milestone_reward_awarded", "referral_reward_awarded"}:
            amount_label = "Reward cost" if reward_type == "free_addon" else "Reward"
        else:
            amount_label = None
        amount_value = f"{amount_text} {currency_text}".rstrip()
        if amount_label:
            lines.append(f"{custom_emoji('money')} <b>{amount_label}: {amount_value}</b>")
        else:
            lines.append(f"{custom_emoji('money')} <b>{amount_value}</b>")

    lines.extend([
        "\u2501" * 18,
        f"{custom_emoji('calendar')} {_timestamp_label(payload.get('occurred_at'))}",
    ])
    return "\n".join(lines)


async def deliver_outbox(bot, backend, settings) -> None:
    """Deliver a bounded batch of public activity announcements."""
    target = channel_target(getattr(settings, "LOG_CHANNEL_ID", ""))
    if target is None:
        return

    try:
        claimed = await backend.claim_public_activity_outbox(limit=20)
    except BackendError as exc:
        log.warning(
            "Could not claim public activity outbox: %s",
            exc.code or exc.status,
        )
        return
    except Exception as exc:  # noqa: BLE001
        log.warning(
            "Could not claim public activity outbox: %s",
            type(exc).__name__,
        )
        return

    for item in claimed:
        if not isinstance(item, dict):
            log.warning("Skipping malformed public activity record")
            continue

        outbox_id = item.get("outbox_id")
        lease_token = item.get("lease_token")
        if not outbox_id or not lease_token:
            log.warning("Skipping public activity record without lease identifiers")
            continue

        try:
            message = _activity_message(item)
            await bot.send_message(
                chat_id=target,
                text=message,
                parse_mode="HTML",
            )
        except (KeyError, TypeError, ValueError) as exc:
            permanent = True
            error = f"Invalid public activity: {type(exc).__name__}"
            log.warning("Invalid public activity %s", outbox_id)
        except TelegramForbiddenError as exc:
            permanent = True
            error = f"Telegram delivery forbidden: {type(exc).__name__}"
        except TelegramBadRequest as exc:
            permanent = "chat not found" in str(exc).lower()
            error = f"Telegram delivery failed: {type(exc).__name__}"
            log.warning(
                "Public activity %s delivery failed: %s",
                outbox_id,
                type(exc).__name__,
            )
        except Exception as exc:  # noqa: BLE001
            permanent = False
            error = f"Public activity delivery failed: {type(exc).__name__}"
            log.warning(
                "Public activity %s delivery failed: %s",
                outbox_id,
                type(exc).__name__,
            )
        else:
            try:
                await backend.acknowledge_public_activity_sent(
                    outbox_id, lease_token
                )
            except Exception as exc:  # noqa: BLE001
                log.warning(
                    "Public activity %s sent but acknowledgement failed: %s",
                    outbox_id,
                    type(exc).__name__,
                )
            continue

        try:
            await backend.fail_public_activity_outbox(
                outbox_id,
                lease_token,
                error,
                permanent=permanent,
            )
        except Exception as exc:  # noqa: BLE001
            log.warning(
                "Could not record public activity failure %s: %s",
                outbox_id,
                type(exc).__name__,
            )
