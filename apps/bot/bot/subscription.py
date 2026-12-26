import logging
import time
from urllib.parse import urlparse

from aiogram import BaseMiddleware
from aiogram.exceptions import TelegramAPIError
from aiogram.types import CallbackQuery, Message

from bot import keyboards as kb
from bot.texts import t

log = logging.getLogger("bot.subscription")
VERIFICATION_TTL_SECONDS = 15 * 60


def _channel_chat_id(link: str) -> str:
    parsed = urlparse(link.strip())
    if parsed.scheme not in ("http", "https") or parsed.netloc.lower() not in (
        "t.me", "www.t.me"
    ):
        raise ValueError("Channel link must be a public t.me URL.")
    path_parts = parsed.path.strip("/").split("/")
    username = path_parts[0] if len(path_parts) == 1 else ""
    if (
        parsed.query
        or parsed.fragment
        or not username
        or username.startswith("+")
        or username.lower() == "joinchat"
    ):
        raise ValueError("Channel link must identify a public channel username.")
    return f"@{username}"


def _is_member(member) -> bool:
    status = getattr(member.status, "value", member.status)
    if status in ("member", "administrator", "creator"):
        return True
    return status == "restricted" and bool(getattr(member, "is_member", False))


async def check_memberships(bot, settings, user_id: int) -> tuple[tuple[bool, bool, bool], bool]:
    links = (settings.CHANNEL1.strip(), settings.CHANNEL2.strip(), settings.LOGS_URL.strip())
    if not all(links):
        log.error("All three required membership destinations must be configured.")
        return (False, False, False), True

    results = []
    check_failed = False
    destinations = ("first channel", "second channel", "Live Store Activity group")
    for destination, link in zip(destinations, links):
        try:
            chat_id = _channel_chat_id(link)
            member = await bot.get_chat_member(chat_id=chat_id, user_id=user_id)
            results.append(_is_member(member))
        except (TelegramAPIError, ValueError):
            log.warning(
                "Could not verify membership for %s. Check the destination configuration "
                "and confirm the bot is an administrator there.",
                destination,
                exc_info=True,
            )
            results.append(False)
            check_failed = True
        except Exception:
            log.exception("Unexpected error while checking channel membership.")
            results.append(False)
            check_failed = True

    return (results[0], results[1], results[2]), check_failed


async def membership_is_current(
    bot, settings, store, user_id: int
) -> tuple[bool, bool, tuple[bool, bool, bool]]:
    verified_at = await store.membership_verified_at(user_id)
    now = time.time()
    if verified_at is not None and 0 <= now - verified_at < VERIFICATION_TTL_SECONDS:
        return True, False, (True, True, True)

    results, check_failed = await check_memberships(bot, settings, user_id)
    if all(results) and not check_failed:
        await store.mark_membership_verified(user_id, now)
        return True, False, results

    await store.clear_membership_verified(user_id)
    return False, check_failed, results


async def send_membership_gate(
    event,
    lang: str,
    settings,
    membership_results: tuple[bool, bool, bool],
    *,
    check_failed: bool = False,
):
    text = t(lang, "subscription_check_failed" if check_failed else "subscription_required")
    markup = kb.subscription_gate_kb(
        lang,
        settings.CHANNEL1.strip(),
        settings.CHANNEL2.strip(),
        settings.LOGS_URL.strip(),
        membership_results,
    )
    if isinstance(event, Message):
        await event.answer(text, reply_markup=markup)
        return
    await event.answer()
    if isinstance(event.message, Message):
        await event.message.answer(text, reply_markup=markup)


class MembershipGateMiddleware(BaseMiddleware):
    async def __call__(self, handler, event, data):
        user = getattr(event, "from_user", None)
        if user is None:
            return await handler(event, data)

        settings = data["settings"]
        store = data["store"]
        bot = data["bot"]

        try:
            admin_ids = {
                int(value.strip())
                for value in settings.ADMIN_IDS.split(",")
                if value.strip()
            }
        except (TypeError, ValueError):
            admin_ids = set()

        if user.id in admin_ids:
            return await handler(event, data)

        if isinstance(event, Message) and event.text and event.text.split()[0].split("@")[0] == "/start":
            return await handler(event, data)

        if isinstance(event, CallbackQuery):
            callback_data = event.data or ""
            if callback_data.startswith("lang:") or callback_data == "membership:verify":
                return await handler(event, data)

        lang = await store.get_lang(user.id)
        if lang is None:
            if isinstance(event, Message):
                await event.answer(t("en", "choose_language"), reply_markup=kb.language_kb())
            elif isinstance(event, CallbackQuery):
                await event.answer()
                if isinstance(event.message, Message):
                    await event.message.answer(
                        t("en", "choose_language"), reply_markup=kb.language_kb()
                    )
            return

        try:
            allowed, check_failed, membership_results = await membership_is_current(
                bot, settings, store, user.id
            )
        except Exception:
            log.exception("Membership verification failed unexpectedly.")
            allowed, check_failed, membership_results = False, True, (False, False, False)

        if not allowed:
            await send_membership_gate(
                event,
                lang,
                settings,
                membership_results,
                check_failed=check_failed,
            )
            return

        return await handler(event, data)
