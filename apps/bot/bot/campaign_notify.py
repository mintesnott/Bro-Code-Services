"""Deliver durable campaign activation announcements."""
from __future__ import annotations

import logging
from datetime import datetime
from html import escape

from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError

from bot.api import BackendError
from bot.texts import t
from bot.visual import custom_emoji

log = logging.getLogger("bot.campaign_notify")


def _date_label(value: str | None) -> str | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value).strftime("%Y-%m-%d")
    except (TypeError, ValueError):
        return value


def _campaign_message(item: dict, lang: str) -> str:
    campaign = item["campaign"]
    name = escape(str(campaign.get("name") or "Campaign"))
    reward_type = str(campaign.get("reward_type") or "")
    campaign_type = str(campaign.get("campaign_type") or "")

    title = t(lang, "campaign_announcement_title").replace("\U0001f4e2 ", "", 1)
    lines = [
        f"{custom_emoji('new')} {title}",
        f"<b>{name}</b>",
    ]

    description = campaign.get("description")
    if description:
        lines.append(f"<i>{escape(str(description))}</i>")

    lines.append("\u2501" * 18)
    type_key = f"campaign_announcement_type_{campaign_type}"
    lines.append(
        f"{custom_emoji('campaign_tag')} {t(lang, type_key)}"
    )

    reward_key = f"campaign_announcement_reward_{reward_type}"
    lines.append(
        f"{custom_emoji('money')} "
        + t(lang, "campaign_announcement_reward", reward_type=t(lang, reward_key))
    )

    if reward_type in {"percentage", "fixed_amount", "store_credit"}:
        value = escape(str(campaign.get("reward_value") or "0"))
        currency = escape(str(campaign.get("currency") or "ETB"))
        lines.append(f"<b>{value} {currency}</b>")
    elif reward_type in {"free_addon", "physical_gift"}:
        product_name = campaign.get("reward_product_name")
        if product_name:
            lines.append(escape(str(product_name)))
        quantity = campaign.get("reward_quantity") or 1
        lines.append(
            t(lang, "campaign_announcement_reward_quantity", count=quantity)
        )

    requirements: list[tuple[str, str]] = []
    minimum_orders = campaign.get("minimum_paid_orders") or 0
    if minimum_orders > 0:
        requirements.append((
            "cart",
            t(lang, "campaign_announcement_minimum_orders", count=minimum_orders),
        ))

    referrals = campaign.get("referrals_required") or 0
    if referrals > 0:
        requirements.append((
            "profile",
            t(lang, "campaign_announcement_referrals", count=referrals),
        ))

    for field, key in (
        ("minimum_purchase_amount", "campaign_announcement_minimum_purchase"),
        ("minimum_qualifying_order_amount", "campaign_announcement_minimum_qualifying"),
        ("minimum_service_amount", "campaign_announcement_minimum_service"),
    ):
        value = campaign.get(field)
        if value is not None:
            requirements.append((
                "money",
                t(
                    lang,
                    key,
                    value=escape(str(value)),
                    currency=escape(str(campaign.get("currency") or "ETB")),
                ),
            ))

    max_discount = campaign.get("max_discount_amount")
    if max_discount is not None:
        requirements.append((
            "discount",
            t(
                lang,
                "campaign_announcement_max_discount",
                value=escape(str(max_discount)),
                currency=escape(str(campaign.get("currency") or "ETB")),
            ),
        ))

    products = campaign.get("eligible_products") or []
    if products:
        names = ", ".join(
            escape(str(product.get("name") or ""))
            for product in products
            if product.get("name")
        )
        if names:
            requirements.append((
                "products",
                t(lang, "campaign_announcement_products", products=names),
            ))

    services = campaign.get("eligible_services") or []
    if services:
        names = ", ".join(
            escape(str(service.get("name") or ""))
            for service in services
            if service.get("name")
        )
        if names:
            requirements.append((
                "categories",
                t(lang, "campaign_announcement_services", services=names),
            ))

    if campaign.get("max_claims") is not None:
        requirements.append((
            "ticket",
            t(
                lang,
                "campaign_announcement_max_claims",
                count=campaign["max_claims"],
            ),
        ))

    if campaign.get("max_winners") is not None:
        requirements.append((
            "trophy",
            t(
                lang,
                "campaign_announcement_max_winners",
                count=campaign["max_winners"],
            ),
        ))

    if requirements:
        lines.extend([
            "\u2501" * 18,
            (
                f"{custom_emoji('target')} "
                f"{t(lang, 'campaign_announcement_requirements')}"
            ),
        ])
        lines.extend(
            f"{custom_emoji(icon)} {requirement}"
            for icon, requirement in requirements
        )

    starts = _date_label(campaign.get("starts_at"))
    ends = _date_label(campaign.get("ends_at"))
    if starts or ends:
        lines.append("\u2501" * 18)
    if starts:
        lines.append(
            f"{custom_emoji('calendar')} "
            + t(lang, "campaign_announcement_starts", date=starts)
        )
    if ends:
        lines.append(
            f"{custom_emoji('clock')} "
            + t(lang, "campaign_announcement_ends", date=ends)
        )

    lines.extend([
        "\u2501" * 18,
        (
            f"{custom_emoji('arrow_right')} "
            f"<i>{t(lang, 'campaign_announcement_footer')}</i>"
        ),
    ])
    return "\n".join(lines)


async def deliver_outbox(bot, backend, store) -> None:
    """Claim and deliver a bounded batch of campaign announcements."""
    try:
        claimed = await backend.claim_campaign_notification_outbox(limit=20)
    except BackendError as exc:
        log.warning(
            "Could not claim campaign notification outbox: %s",
            exc.code or exc.status,
        )
        return
    except Exception as exc:  # noqa: BLE001
        log.warning(
            "Could not claim campaign notification outbox: %s",
            type(exc).__name__,
        )
        return

    for item in claimed:
        outbox_id = item["outbox_id"]
        lease_token = item["lease_token"]
        recipient_id = item["recipient_telegram_id"]

        try:
            lang = await store.get_lang(recipient_id) or "en"
            message = _campaign_message(item, lang)
            await bot.send_message(
                chat_id=recipient_id,
                text=message,
                parse_mode="HTML",
            )
        except TelegramForbiddenError as exc:
            permanent = True
            error = f"Telegram delivery forbidden: {type(exc).__name__}"
        except (KeyError, ValueError) as exc:
            permanent = True
            error = f"Invalid campaign notification: {type(exc).__name__}"
            log.warning("Invalid campaign notification %s", outbox_id)
        except Exception as exc:  # noqa: BLE001
            permanent = (
                isinstance(exc, TelegramBadRequest)
                and "chat not found" in str(exc).lower()
            )
            error = f"Telegram delivery failed: {type(exc).__name__}"
            log.warning(
                "Campaign notification %s failed for recipient %s: %s",
                outbox_id,
                recipient_id,
                str(exc)[:500],
            )
        else:
            try:
                await backend.acknowledge_campaign_notification_sent(
                    outbox_id, lease_token
                )
            except Exception as exc:  # noqa: BLE001
                log.warning(
                    "Campaign notification %s sent but acknowledgement failed: %s",
                    outbox_id,
                    type(exc).__name__,
                )
            continue

        try:
            await backend.fail_campaign_notification_outbox(
                outbox_id,
                lease_token,
                error,
                permanent=permanent,
            )
        except Exception as ack_exc:  # noqa: BLE001
            log.warning(
                "Could not record campaign notification failure %s: %s",
                outbox_id,
                type(ack_exc).__name__,
            )
