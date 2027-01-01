
from __future__ import annotations

import logging
import math
import re
from datetime import UTC, datetime
from decimal import ROUND_CEILING, ROUND_DOWN, ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import quote

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    BufferedInputFile,
    CallbackQuery,
    FSInputFile,
    Message,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
    User,
)
from bro_code_shared.phone_validation import (
    ethiopian_phone_network,
    phone_input_kind,
    valid_ethiopian_phone,
)

from bot import admin_notify
from bot import keyboards as kb
from bot.api import Backend, BackendError
from bot.catalog_image import render_catalog_images
from bot.config import Settings
from bot.events import state_key
from bot.product_description import render_product_description
from bot.store import Store
from bot.subscription import (
    check_memberships,
    membership_is_current,
    send_membership_gate,
)
from bot.texts import (
    MENU_LABELS,
    esc,
    instruction_text,
    method_label,
    money,
    order_items_text,
    order_status_label,
    product_money,
    progress_line,
    status_label,
    t,
)
from bot.visual import custom_emoji, format_product_name, visual_key_for_name

log = logging.getLogger("bot")
router = Router()


class Flow(StatesGroup):
    field = State()          # collecting the details a product needs (phone number, username...)
    mobile_card_amount = State()
    usdt_amount = State()
    proof = State()          # waiting for the customer's SMS / transaction number
    wallet_deposit_amount = State()
    wallet_deposit_reference = State()
    bank_account = State()   # CBE bank transfer without a number: last 4 digits
    bank_name = State()      # CBE bank transfer without a number: name on the account
    recipient_label = State()
    recipient_phone = State()
    recipient_telegram = State()
    gift_phone = State()
    gift_telegram = State()
    customer_phone = State()  # collecting the customer's own profile phone
    crypto_bep20 = State()
    crypto_polygon = State()
    reward_code = State()  # waiting for an optional cart reward code
    buy_now_reward_code = State()  # waiting for a Buy Now reward code


# ------------------------------------------------------------------ helpers
async def _lang(store: Store, user_id: int) -> str:
    return await store.get_lang(user_id) or "en"


async def _send(
    target: Message | CallbackQuery,
    text: str,
    markup=None,
    *,
    answer_callback: bool = True,
) -> None:
    """Edit the current message for button presses; send a new one after typed messages."""
    if isinstance(target, CallbackQuery):
        message = target.message
        if isinstance(message, Message):
            if isinstance(markup, ReplyKeyboardMarkup):
                await message.answer(
                    text,
                    reply_markup=markup,
                    parse_mode="HTML",
                )
            else:
                try:
                    await message.edit_text(
                        text,
                        reply_markup=markup,
                        parse_mode="HTML",
                    )
                except TelegramBadRequest as exc:
                    if "not modified" not in str(exc):
                        await message.answer(
                            text,
                            reply_markup=markup,
                            parse_mode="HTML",
                        )
        if answer_callback:
            await target.answer()
    else:
        await target.answer(
            text,
            reply_markup=markup,
            parse_mode="HTML",
        )


async def _error(
    target: Message | CallbackQuery,
    lang: str,
    exc: Exception,
    *,
    answer_callback: bool = True,
) -> None:
    async def send_error(message: str) -> None:
        if answer_callback:
            await _send(target, message)
        else:
            await _send(target, message, answer_callback=False)
    if (
        isinstance(exc, BackendError)
        and exc.status == 409
        and exc.message.casefold() == "insufficient wallet balance."
    ):
        await send_error(t(lang, "wallet_insufficient_balance"))
        return

    if (
        isinstance(exc, BackendError)
        and exc.status == 409
        and exc.message.casefold()
        == "you have already received the reward available for this referral campaign."
    ):
        await send_error(t(lang, "referral_reward_already_received"))
        return

    if (
        isinstance(exc, BackendError)
        and exc.status == 409
        and exc.message
        == "You can save up to 5 recipients. Delete one before adding another."
    ):
        await send_error(t(lang, "recipient_limit_reached"))
        return

    unreachable = isinstance(exc, BackendError) and exc.status == 0
    if not unreachable:
        status = getattr(exc, "status", "?")
        log.warning("Backend call failed (status %s)", status)
    await send_error(t(lang, "error_unreachable" if unreachable else "error_generic"))


async def _ensure_customer(
    backend: Backend,
    user: User,
    referral_code: str | None = None,
    phone: str | None = None,
) -> None:
    await backend.upsert_customer(
        user.id,
        user.full_name or str(user.id),
        user.username,
        referral_code=referral_code,
        phone=phone,
    )


def _methods(accounts: list[dict]) -> list[str]:
    seen: list[str] = []
    for account in accounts:
        if account["method"] not in seen:
            seen.append(account["method"])
    return seen



def _order_methods(order: dict) -> list[str]:
    methods = _methods(order.get("payment_accounts") or [])
    currency = str(order.get("currency") or "").upper()
    if currency == "ETB" and "wallet" not in methods:
        methods.append("wallet")
    return methods


def _minutes_left(expires_at: str | None, fallback: int) -> int:
    try:
        expires = datetime.fromisoformat(expires_at)  # type: ignore[arg-type]
        seconds = (expires - datetime.now(UTC)).total_seconds()
        return max(1, math.ceil(seconds / 60))
    except (TypeError, ValueError):
        return fallback


async def _home(target: Message | CallbackQuery, lang: str) -> None:
    await _send(target, t(lang, "menu_title"), kb.main_reply_kb(lang))


def _tidy(text: str) -> str:
    """Collapse the blank lines left behind by empty fields."""
    return re.sub(r"\n{3,}", "\n\n", text).strip()


BANNER = Path(__file__).resolve().parent.parent / "assets" / "banner.jpg"


async def _welcome(message: Message, lang: str) -> None:
    """Welcome card with inline navigation and a persistent button bar."""
    username = esc(message.from_user.first_name if message.from_user else "there")
    wave = custom_emoji("welcome_wave")
    if lang == "am":
        greeting = f"\u1230\u120b\u121d {username} {wave}\u1363 "
        greeting += "\u12c8\u12f0 \u1218\u12f0\u1265\u122b\u127d\u1295 "
        greeting += "\u12a5\u1295\u12b3\u1295 \u1260\u12f0\u1205\u1293 \u1218\u1321!\n\n"
    else:
        greeting = f"Hi {username} {wave}, Welcome to the store!\n\n"
    caption = greeting + t(lang, "welcome")
    keyboard = kb.main_reply_kb(lang)

    if BANNER.exists():
        await message.answer_photo(
            FSInputFile(BANNER),
            caption=caption,
            reply_markup=keyboard,
        )
    else:
        await message.answer(caption, reply_markup=keyboard)




async def _prompt_customer_phone(
    message: Message,
    lang: str,
    state: FSMContext,
    *,
    return_to_profile: bool = False,
) -> None:
    await state.update_data(
        customer_phone_return="profile" if return_to_profile else "welcome"
    )
    await state.set_state(Flow.customer_phone)
    await message.answer(
        t(
            lang,
            "profile_phone_prompt" if return_to_profile else "customer_phone_prompt",
        ),
        reply_markup=kb.customer_phone_kb(lang),
    )


async def _continue_customer_onboarding(
    message: Message,
    lang: str,
    state: FSMContext,
    store: Store,
    backend: Backend,
    user: User,
) -> None:
    try:
        profile = await backend.profile(user.id)
    except BackendError as exc:
        await _error(message, lang, exc)
        return

    if profile.get("phone") or await store.seen(f"customer_phone_prompted:{user.id}"):
        await _welcome(message, lang)
        return

    await store.mark(f"customer_phone_prompted:{user.id}")
    await _prompt_customer_phone(message, lang, state)


async def _finish_customer_phone(
    message: Message,
    state: FSMContext,
    backend: Backend,
    phone: str,
    lang: str,
) -> None:
    data = await state.get_data()
    try:
        await _ensure_customer(backend, message.from_user, phone=phone)
    except BackendError as exc:
        await _error(message, lang, exc)
        return

    await state.clear()
    await message.answer(
        t(lang, "customer_phone_saved"),
        reply_markup=ReplyKeyboardRemove(),
    )
    if data.get("customer_phone_return") == "profile":
        await show_profile(message, lang, backend, message.from_user)
    else:
        await _welcome(message, lang)


@router.message(Flow.customer_phone, F.contact)
async def customer_phone_contact(
    message: Message,
    state: FSMContext,
    store: Store,
    backend: Backend,
) -> None:
    lang = await _lang(store, message.from_user.id)
    contact = message.contact
    if contact is None or contact.user_id != message.from_user.id:
        await message.answer(t(lang, "customer_phone_contact_only"))
        return

    phone = re.sub(r"[\s()-]", "", contact.phone_number or "")
    if not _valid_ethiopian_phone(phone, "customer_phone"):
        await message.answer(t(lang, "customer_phone_invalid"))
        return

    await _finish_customer_phone(message, state, backend, phone, lang)


@router.message(Flow.customer_phone, F.text)
async def customer_phone_text(
    message: Message,
    state: FSMContext,
    store: Store,
    backend: Backend,
) -> None:
    lang = await _lang(store, message.from_user.id)
    value = (message.text or "").strip()

    if value == t(lang, "btn_skip_phone"):
        data = await state.get_data()
        await state.clear()
        await message.answer(
            t(lang, "customer_phone_skipped"),
            reply_markup=ReplyKeyboardRemove(),
        )
        if data.get("customer_phone_return") == "profile":
            await show_profile(message, lang, backend, message.from_user)
        else:
            await _welcome(message, lang)
        return

    phone = re.sub(r"[\s()-]", "", value)
    if not _valid_ethiopian_phone(phone, "customer_phone"):
        await message.answer(t(lang, "customer_phone_invalid"))
        return

    await _finish_customer_phone(message, state, backend, phone, lang)


@router.message(Flow.customer_phone)
async def customer_phone_other(message: Message, store: Store) -> None:
    lang = await _lang(store, message.from_user.id)
    await message.answer(t(lang, "customer_phone_prompt"))


# ------------------------------------------------------------------ start, language, menu
@router.message(CommandStart())
async def cmd_start(
    message: Message,
    command: CommandObject,
    state: FSMContext,
    store: Store,
    backend: Backend,
    settings: Settings,
    bot: Bot,
) -> None:
    await state.clear()

    referral_code = (command.args or "").strip()[:64] or None
    if referral_code:
        await store.save_pending_referral(message.from_user.id, referral_code)

    lang = await store.get_lang(message.from_user.id)

    if lang is None:
        await message.answer(
            t("en", "choose_language"),
            reply_markup=kb.language_kb(),
        )
        return

    try:
        allowed, check_failed, membership_results = await membership_is_current(
            bot, settings, store, message.from_user.id
        )
    except Exception:
        log.exception("Membership verification failed during /start.")
        allowed, check_failed, membership_results = False, True, (False, False, False)

    if not allowed:
        await send_membership_gate(
            message,
            lang,
            settings,
            membership_results,
            check_failed=check_failed,
        )
        return

    try:
        # Every /start on this bot refreshes the backend customer record.
        # This also makes existing customers reachable after switching bots.
        await _ensure_customer(
            backend,
            message.from_user,
            referral_code=referral_code,
        )
        if referral_code:
            await store.clear_pending_referral(message.from_user.id)
    except BackendError as exc:
        await _error(message, lang, exc)
        return

    await _continue_customer_onboarding(message, lang, state, store, backend, message.from_user)


@router.callback_query(F.data.startswith("lang:"))
async def choose_language(
    call: CallbackQuery,
    state: FSMContext,
    store: Store,
    backend: Backend,
    settings: Settings,
    bot: Bot,
) -> None:
    lang = call.data.split(":", 1)[1]
    if lang not in ("en", "am"):
        await call.answer()
        return
    await store.set_lang(call.from_user.id, lang)

    try:
        allowed, check_failed, membership_results = await membership_is_current(
            bot, settings, store, call.from_user.id
        )
    except Exception:
        log.exception("Membership verification failed after language selection.")
        allowed, check_failed, membership_results = False, True, (False, False, False)

    if not allowed:
        await send_membership_gate(
            call,
            lang,
            settings,
            membership_results,
            check_failed=check_failed,
        )
        return

    referral_code = await store.get_pending_referral(call.from_user.id)

    try:
        await _ensure_customer(
            backend,
            call.from_user,
            referral_code=referral_code,
        )
        if referral_code:
            await store.clear_pending_referral(call.from_user.id)
    except BackendError as exc:
        await _error(call, lang, exc)
        return
    await _send(call, t(lang, "lang_set"))
    if isinstance(call.message, Message):
        await _continue_customer_onboarding(call.message, lang, state, store, backend, call.from_user)


@router.callback_query(F.data == "membership:verify")
async def verify_membership(
    call: CallbackQuery,
    state: FSMContext,
    store: Store,
    backend: Backend,
    settings: Settings,
    bot: Bot,
) -> None:
    lang = await _lang(store, call.from_user.id)

    try:
        results, check_failed = await check_memberships(
            bot, settings, call.from_user.id
        )
    except Exception:
        log.exception("Membership verification failed unexpectedly.")
        results, check_failed = (False, False, False), True

    if not all(results) or check_failed:
        await store.clear_membership_verified(call.from_user.id)
        await send_membership_gate(
            call,
            lang,
            settings,
            results,
            check_failed=check_failed,
        )
        return

    referral_code = await store.get_pending_referral(call.from_user.id)

    try:
        await _ensure_customer(
            backend,
            call.from_user,
            referral_code=referral_code,
        )
        await store.mark_membership_verified(
            call.from_user.id, datetime.now(UTC).timestamp()
        )
        if referral_code:
            await store.clear_pending_referral(call.from_user.id)
    except BackendError as exc:
        await _error(call, lang, exc)
        return

    await _send(call, t(lang, "lang_set"))
    if isinstance(call.message, Message):
        await _continue_customer_onboarding(call.message, lang, state, store, backend, call.from_user)


@router.message(Command("menu"))
async def cmd_menu(
    message: Message,
    state: FSMContext,
    store: Store,
) -> None:
    await state.clear()
    await _home(message, await _lang(store, message.from_user.id))


@router.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext, store: Store) -> None:
    await state.clear()
    lang = await _lang(store, message.from_user.id)
    await message.answer(t(lang, "flow_cancelled"))


@router.message(Command("language"))
async def cmd_language(message: Message) -> None:
    await message.answer(t("en", "choose_language"), reply_markup=kb.language_kb())


@router.message(Command("shop"))
async def cmd_shop(message: Message, state: FSMContext, store: Store, backend: Backend) -> None:
    await state.clear()
    await show_shop(message, await _lang(store, message.from_user.id), backend)


@router.message(Command("cart"))
async def cmd_cart(message: Message, state: FSMContext, store: Store, backend: Backend) -> None:
    await state.clear()
    lang = await _lang(store, message.from_user.id)
    try:
        await _ensure_customer(backend, message.from_user)
        await show_cart(message, lang, backend, message.from_user.id)
    except BackendError as exc:
        await _error(message, lang, exc)


@router.message(Command("wallet"))
async def cmd_wallet(
    message: Message, state: FSMContext, store: Store, backend: Backend
) -> None:
    await state.clear()
    lang = await _lang(store, message.from_user.id)
    await show_wallet(message, lang, backend, message.from_user.id)


@router.message(Command("orders"))
async def cmd_orders(message: Message, state: FSMContext, store: Store, backend: Backend) -> None:
    await state.clear()
    await show_orders(message, await _lang(store, message.from_user.id), backend, message.from_user.id)


@router.message(Command("help"))
async def cmd_help(message: Message, store: Store, settings: Settings) -> None:
    await show_help(message, await _lang(store, message.from_user.id), settings)


@router.message(Command("pending"))
async def cmd_pending(message: Message, state: FSMContext, store: Store, backend: Backend) -> None:
    await state.clear()
    await show_pending(message, await _lang(store, message.from_user.id), backend, message.from_user.id)


@router.message(Command("profile"))
async def cmd_profile(message: Message, state: FSMContext, store: Store, backend: Backend) -> None:
    await state.clear()
    await show_profile(message, await _lang(store, message.from_user.id), backend, message.from_user)


@router.message(Command("support"))
async def cmd_support(message: Message, state: FSMContext, store: Store, backend: Backend, settings: Settings) -> None:
    await state.clear()
    await show_support(message, await _lang(store, message.from_user.id), backend, settings)


@router.message(Command("policies"))
async def cmd_policies(message: Message, state: FSMContext, store: Store) -> None:
    await state.clear()
    await show_policies(message, await _lang(store, message.from_user.id))


@router.message(Command("referrals"))
async def cmd_referrals(message: Message, state: FSMContext, store: Store, backend: Backend) -> None:
    await state.clear()
    lang = await _lang(store, message.from_user.id)
    try:
        await _ensure_customer(backend, message.from_user)
        await show_referrals(message, lang, backend, message.from_user.id)
    except BackendError as exc:
        await _error(message, lang, exc)


@router.message(F.text.in_(MENU_LABELS["referrals"]))
async def btn_referrals(message: Message, state: FSMContext, store: Store, backend: Backend) -> None:
    await state.clear()
    lang = await _lang(store, message.from_user.id)
    try:
        await _ensure_customer(backend, message.from_user)
        await show_referrals(message, lang, backend, message.from_user.id)
    except BackendError as exc:
        await _error(message, lang, exc)


@router.message(Command("campaigns"))
async def cmd_campaigns(message: Message, state: FSMContext, store: Store) -> None:
    await state.clear()
    lang = await _lang(store, message.from_user.id)
    await show_campaigns_menu(message, lang)


@router.message(F.text.in_(MENU_LABELS["campaigns"]))
async def btn_campaigns(message: Message, state: FSMContext, store: Store) -> None:
    await state.clear()
    lang = await _lang(store, message.from_user.id)
    await show_campaigns_menu(message, lang)


@router.message(F.text.in_(MENU_LABELS["pending"]))
async def btn_pending(message: Message, state: FSMContext, store: Store, backend: Backend) -> None:
    await state.clear()
    await show_pending(message, await _lang(store, message.from_user.id), backend, message.from_user.id)


@router.message(F.text.in_(MENU_LABELS["wallet"]))
async def btn_wallet(
    message: Message, state: FSMContext, store: Store, backend: Backend
) -> None:
    await state.clear()
    lang = await _lang(store, message.from_user.id)
    await show_wallet(message, lang, backend, message.from_user.id)


@router.message(F.text.in_(MENU_LABELS["profile"]))
async def btn_profile(message: Message, state: FSMContext, store: Store, backend: Backend) -> None:
    await state.clear()
    await show_profile(message, await _lang(store, message.from_user.id), backend, message.from_user)


@router.message(F.text.in_(MENU_LABELS["support"]))
async def btn_support(message: Message, state: FSMContext, store: Store, backend: Backend, settings: Settings) -> None:
    await state.clear()
    await show_support(message, await _lang(store, message.from_user.id), backend, settings)


@router.message(F.text.in_(MENU_LABELS["shop"]))
async def btn_shop(message: Message, state: FSMContext, store: Store, backend: Backend) -> None:
    await state.clear()
    await show_shop(message, await _lang(store, message.from_user.id), backend)


@router.message(F.text.in_(MENU_LABELS["cart"]))
async def btn_cart(message: Message, state: FSMContext, store: Store, backend: Backend) -> None:
    await state.clear()
    lang = await _lang(store, message.from_user.id)
    try:
        await _ensure_customer(backend, message.from_user)
        await show_cart(message, lang, backend, message.from_user.id)
    except BackendError as exc:
        await _error(message, lang, exc)


@router.message(F.text.in_(MENU_LABELS["orders"]))
async def btn_orders(message: Message, state: FSMContext, store: Store, backend: Backend) -> None:
    await state.clear()
    await show_orders(message, await _lang(store, message.from_user.id), backend, message.from_user.id)


@router.message(F.text.in_(MENU_LABELS["language"]))
async def btn_language(message: Message, state: FSMContext) -> None:
    await state.clear()
    await _send(message, t("en", "choose_language"), kb.language_kb())


@router.message(F.text.in_(MENU_LABELS["logs"]))
async def btn_logs(message: Message, state: FSMContext, store: Store, settings: Settings) -> None:
    await state.clear()
    lang = await _lang(store, message.from_user.id)
    logs_url = settings.LOGS_URL.strip()
    if logs_url:
        await _send(message, t(lang, "logs_description"), kb.logs_kb(lang, logs_url))
    else:
        await _send(message, t(lang, "logs_description"))


@router.message(F.text.in_(MENU_LABELS["channel"]))
async def btn_channel(message: Message, state: FSMContext, store: Store, settings: Settings) -> None:
    await state.clear()
    await show_channels(message, await _lang(store, message.from_user.id), settings)


@router.message(F.text.in_(MENU_LABELS["help"]))
async def btn_help(message: Message, state: FSMContext, store: Store, settings: Settings) -> None:
    await state.clear()
    await show_help(message, await _lang(store, message.from_user.id), settings)


@router.callback_query(F.data.startswith("menu:"))
async def menu_callback(call: CallbackQuery, state: FSMContext, store: Store, backend: Backend, settings: Settings) -> None:
    await state.clear()
    target = call.data.split(":", 1)[1]
    lang = await _lang(store, call.from_user.id)
    if target == "home":
        await _home(call, lang)
    elif target == "shop":
        await show_shop(call, lang, backend)
    elif target == "cart":
        try:
            await _ensure_customer(backend, call.from_user)
            await show_cart(call, lang, backend, call.from_user.id)
        except BackendError as exc:
            await _error(call, lang, exc)
    elif target == "orders":
        await show_orders(call, lang, backend, call.from_user.id)
    elif target == "pending":
        await show_pending(call, lang, backend, call.from_user.id)
    elif target == "wallet":
        await show_wallet(call, lang, backend, call.from_user.id)
    elif target == "profile":
        await show_profile(call, lang, backend, call.from_user)
    elif target == "rewards":
        try:
            await _ensure_customer(backend, call.from_user)
            await show_rewards(call, lang, backend, call.from_user.id)
        except BackendError as exc:
            await _error(call, lang, exc)
    elif target == "recipients":
        try:
            await _ensure_customer(backend, call.from_user)
            await show_recipients(call, lang, backend, call.from_user.id)
        except BackendError as exc:
            await _error(call, lang, exc)
    elif target == "support":
        await show_support(call, lang, backend, settings)
    elif target == "policies":
        await show_policies(call, lang)
    elif target == "channels":
        await show_channels(call, lang, settings)
    elif target == "campaigns":
        await show_campaigns_menu(call, lang)
    elif target == "discounts":
        try:
            await _ensure_customer(backend, call.from_user)
            await show_campaigns(call, lang, backend)
        except BackendError as exc:
            await _error(call, lang, exc)
    elif target == "referrals":
        try:
            await _ensure_customer(backend, call.from_user)
            await show_referrals(call, lang, backend, call.from_user.id)
        except BackendError as exc:
            await _error(call, lang, exc)
    elif target == "milestones":
        try:
            await _ensure_customer(backend, call.from_user)
            await show_milestones(call, lang, backend, call.from_user.id)
        except BackendError as exc:
            await _error(call, lang, exc)

    elif target == "language":
        await _send(call, t("en", "choose_language"), kb.language_kb())
    elif target == "help":
        await show_help(call, lang, settings)
    else:
        await call.answer()



@router.callback_query(F.data == "profile:phone")
async def profile_phone_update(
    call: CallbackQuery,
    state: FSMContext,
    store: Store,
) -> None:
    await state.clear()
    lang = await _lang(store, call.from_user.id)
    if isinstance(call.message, Message):
        await _prompt_customer_phone(
            call.message, lang, state, return_to_profile=True
        )
    await call.answer()


@router.callback_query(F.data == "profile:crypto")
async def profile_crypto_addresses(
    call: CallbackQuery,
    state: FSMContext,
    store: Store,
    backend: Backend,
) -> None:
    await state.clear()
    lang = await _lang(store, call.from_user.id)
    await show_crypto_addresses(call, lang, backend, call.from_user.id)


@router.callback_query(F.data == "profile:crypto:bep20")
async def profile_crypto_bep20(
    call: CallbackQuery,
    state: FSMContext,
    store: Store,
) -> None:
    await state.clear()
    await state.set_state(Flow.crypto_bep20)
    lang = await _lang(store, call.from_user.id)
    await _send(
        call,
        t(lang, "crypto_bep20_prompt"),
    )


@router.callback_query(F.data == "profile:crypto:polygon")
async def profile_crypto_polygon(
    call: CallbackQuery,
    state: FSMContext,
    store: Store,
) -> None:
    await state.clear()
    await state.set_state(Flow.crypto_polygon)
    lang = await _lang(store, call.from_user.id)
    await _send(
        call,
        t(lang, "crypto_polygon_prompt"),
    )


@router.callback_query(F.data == "profile:crypto:cancel")
async def profile_crypto_cancel(
    call: CallbackQuery,
    state: FSMContext,
    store: Store,
    backend: Backend,
) -> None:
    await state.clear()
    lang = await _lang(store, call.from_user.id)
    await show_crypto_addresses(call, lang, backend, call.from_user.id)


@router.message(Flow.crypto_bep20, F.text)
async def crypto_bep20_text(
    message: Message,
    state: FSMContext,
    store: Store,
    backend: Backend,
) -> None:
    await _save_crypto_address(
        message, state, store, backend, "bep20_address"
    )


@router.message(Flow.crypto_polygon, F.text)
async def crypto_polygon_text(
    message: Message,
    state: FSMContext,
    store: Store,
    backend: Backend,
) -> None:
    await _save_crypto_address(
        message, state, store, backend, "polygon_address"
    )


@router.message(Flow.crypto_bep20)
@router.message(Flow.crypto_polygon)
async def crypto_address_non_text(
    message: Message,
    store: Store,
) -> None:
    lang = await _lang(store, message.from_user.id)
    await message.answer(t(lang, "crypto_address_invalid"))


@router.callback_query(F.data == "cartview")
async def cart_view_callback(
    call: CallbackQuery,
    state: FSMContext,
    store: Store,
    backend: Backend,
) -> None:
    lang = await _lang(store, call.from_user.id)
    try:
        await _ensure_customer(backend, call.from_user)
        await show_cart(call, lang, backend, call.from_user.id, state=state)
    except BackendError as exc:
        await _error(call, lang, exc)


@router.callback_query(F.data.startswith("carteditamount:"))
async def cart_edit_amount_callback(
    call: CallbackQuery,
    state: FSMContext,
    store: Store,
    backend: Backend,
) -> None:
    lang = await _lang(store, call.from_user.id)
    item_id = call.data.split(":", 1)[1]

    try:
        await _ensure_customer(backend, call.from_user)
        cart = await backend.cart(call.from_user.id)
        item = next(
            (entry for entry in cart.get("items", []) if str(entry["id"]) == item_id),
            None,
        )
        if item is None or item.get("pricing_mode") not in {"mobile_card", "usdt"}:
            await _send(call, t(lang, "cart_item_missing"))
            await show_cart(call, lang, backend, call.from_user.id, state=state)
            return

        await state.clear()
        if item.get("pricing_mode") == "usdt":
            await state.update_data(
                usdt_action="cart_edit",
                usdt_mode="usdt",
                cart_item_id=item_id,
                product_id=str(item["product_id"]),
            )
            await state.set_state(Flow.usdt_amount)
            await _send(
                call,
                t(lang, "usdt_amount_prompt"),
                kb.usdt_amount_kb(lang, "usdt"),
            )
        else:
            await state.update_data(
                mobile_card_action="cart_edit",
                cart_item_id=item_id,
                product_id=str(item["product_id"]),
            )
            await state.set_state(Flow.mobile_card_amount)
            await _send(
                call,
                t(lang, "mobile_card_amount_prompt"),
                kb.purchase_back_kb(lang),
            )
    except BackendError as exc:
        await _error(call, lang, exc)


@router.callback_query(F.data.startswith("cartinc:") | F.data.startswith("cartdec:"))
async def cart_quantity_callback(
    call: CallbackQuery,
    state: FSMContext,
    store: Store,
    backend: Backend,
) -> None:
    lang = await _lang(store, call.from_user.id)
    action, item_id = call.data.split(":", 1)

    try:
        await _ensure_customer(backend, call.from_user)
        cart = await backend.cart(call.from_user.id)
        item = next(
            (entry for entry in cart.get("items", []) if str(entry["id"]) == item_id),
            None,
        )
        if item is None:
            await _send(call, t(lang, "cart_item_missing"))
            await show_cart(call, lang, backend, call.from_user.id, state=state)
            return

        if item.get("pricing_mode") in {"mobile_card", "usdt"}:
            await show_cart(call, lang, backend, call.from_user.id, state=state)
            return

        quantity = int(item["quantity"])
        new_quantity = quantity + 1 if action == "cartinc" else quantity - 1
        if new_quantity < 1 or new_quantity > 20:
            await show_cart(call, lang, backend, call.from_user.id, state=state)
            return

        await backend.update_cart_item(
            call.from_user.id,
            item_id,
            quantity=new_quantity,
        )
        await state.update_data(cart_reward_code=None, cart_reward_preview=None)
        await show_cart(call, lang, backend, call.from_user.id, state=state)
    except BackendError as exc:
        if exc.status == 409:
            await _send(call, t(lang, "cart_stock_changed"), kb.cart_kb(lang, []))
        else:
            await _error(call, lang, exc)


@router.callback_query(F.data.startswith("cartdel:"))
async def cart_remove_callback(
    call: CallbackQuery,
    state: FSMContext,
    store: Store,
    backend: Backend,
) -> None:
    lang = await _lang(store, call.from_user.id)
    item_id = call.data.split(":", 1)[1]
    try:
        await _ensure_customer(backend, call.from_user)
        await backend.remove_cart_item(call.from_user.id, item_id)
        await state.update_data(cart_reward_code=None, cart_reward_preview=None)
        await show_cart(call, lang, backend, call.from_user.id, state=state)
    except BackendError as exc:
        await _error(call, lang, exc)


@router.callback_query(F.data == "cartcheckout")
async def cart_checkout_callback(
    call: CallbackQuery,
    state: FSMContext,
    store: Store,
    backend: Backend,
    settings: Settings,
    bot: Bot,
) -> None:
    await call.answer()
    lang = await _lang(store, call.from_user.id)
    try:
        await _ensure_customer(backend, call.from_user)
        data = await state.get_data()
        order = await backend.checkout_cart(
            call.from_user.id,
            reward_code=data.get("cart_reward_code"),
        )
    except BackendError as exc:
        if exc.code == "reward_unavailable":
            await state.update_data(
                cart_reward_code=None,
                cart_reward_preview=None,
            )
            await show_cart(
                call,
                lang,
                backend,
                call.from_user.id,
                state=state,
                answer_callback=False,
            )
            if isinstance(call.message, Message):
                await call.message.answer(
                    t(
                        lang,
                        "cart_reward_invalid",
                        message=t(lang, "reward_code_unavailable"),
                    ),
                    parse_mode="HTML",
                )
        elif exc.status == 409:
            await state.update_data(cart_reward_code=None, cart_reward_preview=None)
            await _send(
                call,
                t(lang, "cart_checkout_unavailable"),
                kb.cart_kb(lang, []),
                answer_callback=False,
            )
        else:
            await _error(call, lang, exc, answer_callback=False)
        return

    await state.clear()
    await store.watch(
        order["order_number"],
        call.from_user.id,
        state_key(order["status"], None),
    )

    methods = _order_methods(order)
    if not methods:
        await _send(
            call,
            t(lang, "no_methods"),
            kb.back_menu_kb(lang),
            answer_callback=False,
        )
        return

    await _send(
        call,
        t(lang, "order_created", order=order["order_number"]),
        kb.methods_kb(lang, order["order_number"], methods),
        answer_callback=False,
    )


@router.callback_query(F.data == "buynowreward")
async def buy_now_reward_prompt_callback(
    call: CallbackQuery,
    state: FSMContext,
    store: Store,
) -> None:
    lang = await _lang(store, call.from_user.id)
    data = await state.get_data()
    if not data.get("product_id"):
        await _send(call, t(lang, "session_expired"))
        return
    await state.set_state(Flow.buy_now_reward_code)
    if data.get("pricing_mode") == "usdt":
        await _send(call, t(lang, "usdt_reward_unavailable"))
        await _show_confirm(call, state, lang)
        return
    await _send(call, t(lang, "cart_reward_prompt"))


@router.callback_query(F.data == "buynowreward:remove")
async def buy_now_reward_remove_callback(
    call: CallbackQuery,
    state: FSMContext,
    store: Store,
) -> None:
    lang = await _lang(store, call.from_user.id)
    await state.update_data(
        buy_now_reward_code=None,
        buy_now_reward_preview=None,
    )
    await state.set_state(None)
    await _show_confirm(call, state, lang)


@router.message(Flow.buy_now_reward_code, F.text)
async def buy_now_reward_code_message(
    message: Message,
    state: FSMContext,
    store: Store,
    backend: Backend,
) -> None:
    lang = await _lang(store, message.from_user.id)
    reward_code = (message.text or "").strip()
    if not reward_code:
        await message.answer(t(lang, "cart_reward_prompt"))
        return

    data = await state.get_data()
    if not data.get("product_id"):
        await state.clear()
        await message.answer(t(lang, "session_expired"))
        return

    is_gift = bool(data.get("is_gift"))
    saved_recipient_id = data.get("saved_recipient_id") if is_gift else None
    recipient_data = (
        data.get("recipient_data")
        if is_gift and not saved_recipient_id
        else None
    )
    item = {
        "product_id": data["product_id"],
        "quantity": 1,
        "customer_input": data.get("answers", {}),
        "is_gift": is_gift,
    }
    if recipient_data is not None:
        item["recipient_data"] = recipient_data
    if saved_recipient_id is not None:
        item["saved_recipient_id"] = saved_recipient_id

    try:
        await _ensure_customer(backend, message.from_user)
        preview = await backend.preview_order_reward(
            message.from_user.id,
            [item],
            reward_code,
        )
    except BackendError as exc:
        await _error(message, lang, exc)
        return

    await state.set_state(None)
    if not preview.get("is_valid"):
        await message.answer(
            t(lang, "cart_reward_invalid", message=esc(preview.get("message") or "")),
            parse_mode="HTML",
        )
        await _show_confirm(message, state, lang)
        return

    await state.update_data(
        buy_now_reward_code=reward_code,
        buy_now_reward_preview=preview,
    )
    await _show_confirm(message, state, lang)


@router.callback_query(F.data == "cartreward")
async def cart_reward_prompt_callback(
    call: CallbackQuery,
    state: FSMContext,
    store: Store,
) -> None:
    lang = await _lang(store, call.from_user.id)
    await state.set_state(Flow.reward_code)
    await _send(call, t(lang, "cart_reward_prompt"))


@router.callback_query(F.data == "cartreward:remove")
async def cart_reward_remove_callback(
    call: CallbackQuery,
    state: FSMContext,
    store: Store,
    backend: Backend,
) -> None:
    lang = await _lang(store, call.from_user.id)
    await state.update_data(cart_reward_code=None, cart_reward_preview=None)
    await state.set_state(None)
    await show_cart(call, lang, backend, call.from_user.id, state=state)


@router.message(Flow.reward_code, F.text)
async def cart_reward_code_message(
    message: Message,
    state: FSMContext,
    store: Store,
    backend: Backend,
) -> None:
    lang = await _lang(store, message.from_user.id)
    reward_code = (message.text or "").strip()
    if not reward_code:
        await message.answer(t(lang, "cart_reward_prompt"))
        return

    try:
        await _ensure_customer(backend, message.from_user)
        preview = await backend.preview_cart_reward(message.from_user.id, reward_code)
    except BackendError as exc:
        await _error(message, lang, exc)
        return

    if not preview.get("is_valid"):
        await message.answer(
            t(lang, "cart_reward_invalid", message=esc(preview.get("message") or "")),
            parse_mode="HTML",
        )
        await state.set_state(None)
        await show_cart(message, lang, backend, message.from_user.id, state=state)
        return

    await state.update_data(
        cart_reward_code=reward_code,
        cart_reward_preview=preview,
    )
    await state.set_state(None)
    await show_cart(message, lang, backend, message.from_user.id, state=state)


@router.message(Flow.buy_now_reward_code)
@router.message(Flow.reward_code)
async def reward_code_non_text(message: Message, store: Store) -> None:
    lang = await _lang(store, message.from_user.id)
    await message.answer(t(lang, "cart_reward_prompt"))


@router.callback_query(F.data.startswith("refinvite:"))
async def create_referral_link(
    call: CallbackQuery,
    bot: Bot,
    store: Store,
    backend: Backend,
) -> None:
    lang = await _lang(store, call.from_user.id)
    campaign_id = call.data.split(":", 1)[1]

    try:
        invite = await backend.create_referral_invite(call.from_user.id, campaign_id)
        bot_user = await bot.get_me()
        if not bot_user.username:
            raise RuntimeError("The Telegram bot does not have a username.")

        invite_url = f"https://t.me/{bot_user.username}?start={invite['start_parameter']}"
        share_url = f"https://t.me/share/url?url={quote(invite_url, safe='')}"
        message_lines = [
            t(lang, "referral_link_ready"),
            "",
            t(lang, "referral_campaign", name=esc(str(invite.get("name") or "Referral"))),
        ]
        if invite.get("description"):
            message_lines.append(esc(str(invite["description"])))

        products = invite.get("eligible_product_names") or []
        product_names = ", ".join(esc(str(name)) for name in products)
        if product_names:
            message_lines.append(
                t(lang, "referral_eligible_products", products=product_names)
            )
        if invite.get("minimum_qualifying_order_amount") is not None:
            message_lines.append(
                t(
                    lang,
                    "referral_minimum_purchase",
                    value=money(invite["minimum_qualifying_order_amount"]),
                    currency=esc(str(invite.get("currency") or "ETB")),
                )
            )
        message_lines.extend([
            t(
                lang,
                "referral_reward",
                value=money(invite["reward_value"]),
                currency=esc(str(invite.get("currency") or "ETB")),
                reward_type=esc(str(invite.get("reward_type") or "")),
            ),
            t(lang, "referral_target", count=invite["referrals_required"]),
        ])
        if invite.get("max_winners") is not None:
            message_lines.append(
                t(lang, "referral_max_winners", count=invite["max_winners"])
            )
        if invite.get("expires_at"):
            message_lines.append(
                t(lang, "referral_invite_expires", date=esc(_date(invite["expires_at"])))
            )
        message_lines.extend(["", f"<code>{esc(invite_url)}</code>"])
        message = "\n".join(message_lines)
        await _send(
            call,
            message,
            kb.referral_link_kb(lang, share_url),
        )
    except BackendError as exc:
        await _error(call, lang, exc)
    except (KeyError, RuntimeError):
        log.exception("Could not create referral invite link")
        await _send(call, t(lang, "referral_invite_error"))


@router.callback_query(F.data.startswith("campaignclaim:"))
async def claim_campaign(call: CallbackQuery, store: Store, backend: Backend) -> None:
    lang = await _lang(store, call.from_user.id)
    campaign_id = call.data.split(":", 1)[1]
    try:
        await _ensure_customer(backend, call.from_user)
        result = await backend.claim_campaign(campaign_id, call.from_user.id)
        code = esc(str(result["code"]))
        await _send(call, t(lang, "campaign_claim_success", code=code))
    except BackendError as exc:
        log.warning("Campaign claim failed with status %s", exc.status)
        await _send(call, t(lang, "campaign_claim_failed"))
    except (KeyError, TypeError):
        log.exception("Unexpected campaign claim response")
        await _send(call, t(lang, "campaign_claim_failed"))


@router.callback_query(F.data == "flow:cancel")
async def flow_cancel(call: CallbackQuery, state: FSMContext, store: Store) -> None:
    await state.clear()
    lang = await _lang(store, call.from_user.id)
    await _send(call, t(lang, "flow_cancelled"))


def _links(settings: Settings) -> dict[str, str]:
    return {"reviews": settings.REVIEWS_URL.strip()}


def _support_line(lang: str, settings: Settings) -> str:
    contact = settings.SUPPORT_CONTACT.strip()
    return t(lang, "support_line", contact=esc(contact)) if contact else t(lang, "support_none")


def _date(value: str | None) -> str:
    try:
        return datetime.fromisoformat(value).strftime("%d/%m/%Y")  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return str(value or "")[:10]


async def show_campaigns_menu(
    target: Message | CallbackQuery,
    lang: str,
) -> None:
    await _send(target, t(lang, "campaigns_menu_title"), kb.campaigns_menu_kb(lang))


async def show_campaigns(
    target: Message | CallbackQuery,
    lang: str,
    backend: Backend,
) -> None:
    campaigns = await backend.campaigns()
    if not campaigns:
        await _send(target, t(lang, "campaigns_empty"), kb.campaigns_kb(lang, []))
        return

    lines = [t(lang, "campaigns_title")]
    for campaign in campaigns:
        currency = esc(str(campaign.get("currency") or "ETB"))
        reward_type = campaign.get("reward_type")
        value = money(campaign.get("reward_value", 0))

        lines.extend(["", t(lang, "campaign_item", name=esc(str(campaign.get("name") or "")))])

        if campaign.get("description"):
            lines.append(esc(str(campaign["description"])))

        if reward_type == "percentage":
            lines.append(t(lang, "campaign_reward_percentage", value=value))
        else:
            lines.append(t(lang, "campaign_reward_fixed", value=value, currency=currency))

        if campaign.get("max_discount_amount") is not None:
            lines.append(t(lang, "campaign_max_discount", value=money(campaign["max_discount_amount"]), currency=currency))

        if campaign.get("minimum_paid_orders", 0):
            lines.append(t(lang, "campaign_minimum_orders", count=campaign["minimum_paid_orders"]))

        if campaign.get("minimum_purchase_amount") is not None:
            lines.append(t(lang, "campaign_minimum_purchase", value=money(campaign["minimum_purchase_amount"]), currency=currency))

        if campaign.get("remaining_claims") is not None:
            lines.append(t(lang, "campaign_remaining", count=campaign["remaining_claims"]))

    await _send(target, "\n".join(lines), kb.campaigns_kb(lang, campaigns))


async def show_referrals(
    target: Message | CallbackQuery,
    lang: str,
    backend: Backend,
    user_id: int,
) -> None:
    campaigns = await backend.referral_campaigns()
    progress = await backend.referral_progress(user_id)
    progress_by_id = {str(item["campaign_id"]): item for item in progress}

    if not campaigns:
        await _send(target, t(lang, "referrals_empty"), kb.referral_campaigns_kb(lang, []))
        return

    lines = [t(lang, "referrals_title")]
    for campaign in campaigns:
        item = progress_by_id.get(str(campaign["campaign_id"]), campaign)
        lines.extend([
            "",
            t(lang, "referral_campaign", name=esc(campaign["name"])),
        ])
        if campaign.get("description"):
            lines.append(esc(campaign["description"]))
        products = campaign.get("eligible_product_names") or []
        product_names = ", ".join(esc(str(name)) for name in products)
        if product_names:
            lines.append(
                t(lang, "referral_eligible_products", products=product_names)
            )
        if campaign.get("minimum_qualifying_order_amount") is not None:
            lines.append(
                t(
                    lang,
                    "referral_minimum_purchase",
                    value=money(campaign["minimum_qualifying_order_amount"]),
                    currency=esc(str(campaign.get("currency") or "ETB")),
                )
            )
        if campaign.get("max_winners") is not None:
            lines.append(
                t(lang, "referral_max_winners", count=campaign["max_winners"])
            )
        if campaign.get("ends_at"):
            lines.append(
                t(lang, "referral_campaign_ends", date=esc(_date(campaign["ends_at"])))
            )
        lines.extend([
            t(lang, "referral_reward",
              value=money(campaign["reward_value"]),
              currency=esc(campaign["currency"]),
              reward_type=esc(campaign["reward_type"])),
            t(lang, "referral_progress"),
            t(lang, "referral_pending", count=item.get("pending_referrals", 0)),
            t(lang, "referral_qualified", count=item.get("qualified_referrals", 0)),
            t(lang, "referral_target", count=campaign["referrals_required"]),
        ])
        if item.get("claim_status"):
            lines.append(t(lang, "referral_claim", status=esc(item["claim_status"])))

    await _send(target, "\n".join(lines), kb.referral_campaigns_kb(lang, campaigns))


async def show_milestones(
    target: Message | CallbackQuery,
    lang: str,
    backend: Backend,
    user_id: int,
) -> None:
    milestones = await backend.milestone_progress(user_id)
    if not milestones:
        await _send(target, t(lang, "milestones_empty"), kb.milestones_kb(lang))
        return

    lines = [t(lang, "milestones_title")]
    for item in milestones:
        currency = esc(str(item.get("currency") or "ETB"))
        lines.extend([
            "",
            t(lang, "milestone_item", name=esc(str(item.get("name") or ""))),
        ])
        if item.get("description"):
            lines.append(esc(str(item["description"])))

        lines.extend([
            t(
                lang,
                "milestone_progress",
                completed=item.get("completed_orders", 0),
                required=item.get("minimum_completed_orders", 0),
            ),
            t(
                lang,
                "milestone_reward",
                value=money(item.get("reward_value", 0)),
                currency=currency,
                reward_type=esc(str(item.get("reward_type", ""))),
            ),
        ])
        if item.get("claim_status"):
            lines.append(
                t(lang, "milestone_claim_status", status=esc(str(item["claim_status"])))
            )

    await _send(target, "\n".join(lines), kb.milestones_kb(lang))


async def show_help(target: Message | CallbackQuery, lang: str, settings: Settings) -> None:
    await _send(target, t(lang, "help", support=_support_line(lang, settings)), kb.help_kb(lang, _links(settings)))


async def show_channels(target: Message | CallbackQuery, lang: str, settings: Settings) -> None:
    await _send(
        target,
        t(lang, "btn_channel"),
        kb.channels_kb(lang, settings.CHANNEL1.strip(), settings.CHANNEL2.strip()),
    )


async def show_pending(target: Message | CallbackQuery, lang: str, backend: Backend, user_id: int) -> None:
    try:
        orders = await backend.my_orders(user_id)
    except BackendError as exc:
        if exc.status != 404:
            await _error(target, lang, exc)
            return
        orders = []
    waiting = [o for o in orders if o["status"] in ("pending_payment", "payment_submitted")]
    if not waiting:
        await _send(target, t(lang, "pending_empty"), kb.back_orders_kb(lang))
        return
    await _send(
        target,
        t(lang, "pending_title"),
        kb.orders_kb(lang, waiting, pending_view=True),
    )


@router.callback_query(F.data == "wallet:refresh")
async def wallet_refresh(
    call: CallbackQuery, state: FSMContext, store: Store, backend: Backend
) -> None:
    await state.clear()
    lang = await _lang(store, call.from_user.id)
    await show_wallet(call, lang, backend, call.from_user.id)


@router.callback_query(F.data == "wallet:deposit")
async def wallet_deposit_start(
    call: CallbackQuery, state: FSMContext, store: Store
) -> None:
    await state.clear()
    lang = await _lang(store, call.from_user.id)
    await _send(call, t(lang, "wallet_deposit_title"), kb.wallet_deposit_methods_kb(lang))


@router.callback_query(F.data.startswith("wallet:deposit_method:"))
async def wallet_deposit_choose_method(
    call: CallbackQuery, state: FSMContext, store: Store, backend: Backend
) -> None:
    lang = await _lang(store, call.from_user.id)
    method = call.data.rsplit(":", 1)[-1]
    if method not in {"telebirr", "bank_transfer"}:
        await call.answer()
        return

    try:
        accounts = await backend.receiving_accounts()
    except BackendError as exc:
        await _error(call, lang, exc)
        return

    accounts = [a for a in accounts if a.get("method") == method]
    if not accounts:
        await _send(
            call,
            t(lang, "wallet_no_receiving_accounts"),
            kb.wallet_deposit_methods_kb(lang),
        )
        return

    await state.clear()
    await state.update_data(method=method)
    await _send(
        call,
        t(lang, "wallet_deposit_title"),
        kb.wallet_receiving_accounts_kb(lang, method, accounts),
    )


@router.callback_query(F.data.startswith("wallet:acct:"))
async def wallet_deposit_choose_account(
    call: CallbackQuery, state: FSMContext, store: Store, backend: Backend
) -> None:
    lang = await _lang(store, call.from_user.id)
    account_id = call.data.removeprefix("wallet:acct:")
    if not account_id:
        await call.answer()
        return

    try:
        accounts = await backend.receiving_accounts()
    except BackendError as exc:
        await _error(call, lang, exc)
        return

    account = next(
        (item for item in accounts if str(item.get("id")) == account_id),
        None,
    )
    if account is None or account.get("method") not in {"telebirr", "bank_transfer"}:
        await _send(
            call,
            t(lang, "wallet_no_receiving_accounts"),
            kb.wallet_deposit_methods_kb(lang),
        )
        return

    method = str(account["method"])

    await state.clear()
    await state.update_data(
        method=method,
        receiving_account_id=account_id,
    )
    await state.set_state(Flow.wallet_deposit_amount)

    details = (
        f"{custom_emoji({'telebirr': 'telebirr', 'cbe_birr': 'cbe_birr', 'bank_transfer': 'bank_transfer'}.get(method, 'payments'))} <b>{esc(str(account.get('label') or method_label(lang, method)))}</b>\n"
        f"Account name: <b>{esc(str(account.get('account_name') or '—'))}</b>\n"
        f"Account number: <code>{esc(str(account.get('account_number') or '—'))}</code>"
    )
    instructions = account.get("instructions")
    if instructions:
        details += f"\n\n{esc(str(instructions))}"

    await _send(
        call,
        details + "\n\n" + t(lang, "wallet_deposit_amount_prompt"),
    )


@router.message(Flow.wallet_deposit_amount, F.text)
async def wallet_deposit_get_amount(
    message: Message, state: FSMContext, store: Store
) -> None:
    lang = await _lang(store, message.from_user.id)
    raw = (message.text or "").strip()
    try:
        amount = Decimal(raw)
    except InvalidOperation:
        await message.answer(t(lang, "wallet_deposit_invalid_amount"))
        return

    if (
        not amount.is_finite()
        or amount <= 0
        or amount > Decimal("9999999999.99")
        or amount.as_tuple().exponent < -2
    ):
        await message.answer(t(lang, "wallet_deposit_invalid_amount"))
        return

    await state.update_data(amount=f"{amount:.2f}")
    await state.set_state(Flow.wallet_deposit_reference)
    data = await state.get_data()
    prompt_key = (
        "wallet_deposit_bank_transfer_reference_prompt"
        if data.get("method") == "bank_transfer"
        else "wallet_deposit_reference_prompt"
    )
    await message.answer(t(lang, prompt_key))


@router.message(Flow.wallet_deposit_amount)
async def wallet_deposit_amount_not_text(message: Message, store: Store) -> None:
    lang = await _lang(store, message.from_user.id)
    await message.answer(t(lang, "wallet_deposit_invalid_amount"))


@router.message(Flow.wallet_deposit_reference, F.text)
async def wallet_deposit_get_reference(
    message: Message, state: FSMContext, store: Store, backend: Backend
) -> None:
    lang = await _lang(store, message.from_user.id)
    reference = (message.text or "").strip()
    data = await state.get_data()
    method = str(data["method"])
    is_receipt_url = reference.startswith("https://")

    if method == "bank_transfer":
        if not is_receipt_url or len(reference) > 500:
            await message.answer(t(lang, "wallet_deposit_invalid_cbe_receipt_link"))
            return
    elif method == "telebirr":
        if (
            is_receipt_url
            or reference.startswith("http://")
            or not 4 <= len(reference) <= 100
        ):
            await message.answer(t(lang, "wallet_deposit_invalid_reference"))
            return
    else:
        await message.answer(t(lang, "wallet_deposit_invalid_reference"))
        return

    payload = {
        "telegram_id": message.from_user.id,
        "amount": data["amount"],
        "method": data["method"],
        "receiving_account_id": data["receiving_account_id"],
    }
    if is_receipt_url:
        payload["proof_url"] = reference
    else:
        payload["reference"] = reference
    try:
        deposit = await backend.create_wallet_deposit(payload)
    except BackendError as exc:
        await _error(message, lang, exc)
        return

    await state.clear()
    status = str(deposit.get("status") or "pending")
    status_key = f"wallet_status_{status}"
    try:
        translated_status = t(lang, status_key)
    except KeyError:
        translated_status = esc(status.replace("_", " ").title())

    await message.answer(
        t(
            lang,
            "wallet_deposit_submitted",
            amount=money(deposit.get("amount") or data["amount"]),
            currency=esc(str(deposit.get("currency") or "ETB")),
            status=translated_status,
        ),
        parse_mode="HTML",
        reply_markup=kb.wallet_history_kb(lang),
    )


@router.message(Flow.wallet_deposit_reference)
async def wallet_deposit_reference_not_text(message: Message, store: Store) -> None:
    lang = await _lang(store, message.from_user.id)
    await message.answer(t(lang, "wallet_deposit_invalid_reference"))


@router.callback_query(F.data == "wallet:deposits")
async def wallet_show_deposits(
    call: CallbackQuery, store: Store, backend: Backend
) -> None:
    lang = await _lang(store, call.from_user.id)
    try:
        deposits = await backend.wallet_deposits(call.from_user.id)
    except BackendError as exc:
        await _error(call, lang, exc)
        return

    lines = [t(lang, "wallet_deposits_title"), "━━━━━━━━━━━━━━━━━━"]
    if not deposits:
        lines.append(t(lang, "wallet_deposits_empty"))
    else:
        for item in deposits:
            status = str(item.get("status") or "pending")
            try:
                label = t(lang, f"wallet_status_{status}")
            except KeyError:
                label = esc(status.replace("_", " ").title())
            lines.append(
                t(
                    lang,
                    "wallet_deposit_item",
                    amount=money(item.get("amount") or 0),
                    currency=esc(str(item.get("currency") or "ETB")),
                    status=label,
                    reference=esc(str(item.get("claimed_reference") or "—")),
                    date=esc(_date(item.get("created_at"))),
                )
            )

    await _send(call, "\n".join(lines), kb.wallet_history_kb(lang))


@router.callback_query(F.data == "wallet:transactions")
async def wallet_show_transactions(
    call: CallbackQuery, store: Store, backend: Backend
) -> None:
    lang = await _lang(store, call.from_user.id)
    try:
        transactions = await backend.wallet_transactions(call.from_user.id)
    except BackendError as exc:
        await _error(call, lang, exc)
        return

    lines = [t(lang, "wallet_transactions_title"), "━━━━━━━━━━━━━━━━━━"]
    if not transactions:
        lines.append(t(lang, "wallet_transactions_empty"))
    else:
        for item in transactions:
            transaction_type = esc(
                str(item.get("transaction_type") or "transaction").replace("_", " ").title()
            )
            lines.append(
                t(
                    lang,
                    "wallet_transaction_item",
                    type=transaction_type,
                    amount=money(item.get("amount") or 0),
                    currency=esc(str(item.get("currency") or "ETB")),
                    balance=money(item.get("balance_after") or 0),
                    date=esc(_date(item.get("created_at"))),
                )
            )

    await _send(call, "\n".join(lines), kb.wallet_history_kb(lang))


async def show_wallet(
    target: Message | CallbackQuery,
    lang: str,
    backend: Backend,
    telegram_id: int,
) -> None:
    try:
        wallet = await backend.wallet(telegram_id)
    except BackendError as exc:
        await _error(target, lang, exc)
        return

    balance = money(Decimal(str(wallet.get("balance") or 0)))
    currency = esc(str(wallet.get("currency") or "ETB"))
    text = (
        f"{t(lang, 'wallet_title')}\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"{t(lang, 'wallet_overview', balance=balance, currency=currency)}"
    )
    await _send(target, text, kb.wallet_kb(lang))


async def show_profile(target: Message | CallbackQuery, lang: str, backend: Backend, user: User) -> None:
    try:
        await _ensure_customer(backend, user)
        profile = await backend.profile(user.id)
    except BackendError as exc:
        await _error(target, lang, exc)
        return
    username = f"@{esc(profile['telegram_username'])}" if profile.get("telegram_username") else t(lang, "profile_none")
    text = t(
        lang, "profile",
        name=esc(profile["full_name"]), username=username, tid=profile["telegram_id"],
        since=_date(profile.get("member_since")), delivered=profile["orders_completed"],
        total=profile["orders_total"], language=t(lang, "language_name"),
        phone=esc(profile.get("phone") or t(lang, "profile_none")),
    )
    await _send(target, text, kb.profile_kb(lang))


async def show_crypto_addresses(
    target: Message | CallbackQuery,
    lang: str,
    backend: Backend,
    telegram_id: int,
) -> None:
    try:
        profile = await backend.profile(telegram_id)
    except BackendError as exc:
        await _error(target, lang, exc)
        return

    bep20 = esc(profile.get("bep20_address") or t(lang, "profile_none"))
    polygon = esc(profile.get("polygon_address") or t(lang, "profile_none"))
    await _send(
        target,
        t(lang, "crypto_addresses_overview", bep20=bep20, polygon=polygon),
        kb.crypto_addresses_kb(lang),
    )


async def _save_crypto_address(
    message: Message,
    state: FSMContext,
    store: Store,
    backend: Backend,
    field_name: str,
) -> None:
    lang = await _lang(store, message.from_user.id)
    value = (message.text or "").strip()

    if not re.fullmatch(r"0x[a-fA-F0-9]{40}", value):
        await message.answer(t(lang, "crypto_address_invalid"))
        return

    try:
        await _ensure_customer(backend, message.from_user)
        await backend.update_crypto_addresses(
            message.from_user.id,
            **{field_name: value},
        )
    except BackendError as exc:
        await _error(message, lang, exc)
        return

    await state.clear()
    await message.answer(t(lang, "crypto_address_saved"))
    await show_crypto_addresses(message, lang, backend, message.from_user.id)


async def show_rewards(
    target: Message | CallbackQuery,
    lang: str,
    backend: Backend,
    telegram_id: int,
) -> None:
    try:
        rewards = await backend.my_rewards(telegram_id)
    except BackendError as exc:
        await _error(target, lang, exc)
        return

    if not rewards:
        await _send(
            target,
            f"{t(lang, 'my_rewards_title')}\n\n{t(lang, 'my_rewards_empty')}",
            kb.my_rewards_kb(lang),
        )
        return

    sections = [t(lang, "my_rewards_title")]
    for reward in rewards:
        sections.append(
            t(
                lang,
                "my_reward_item",
                name=esc(reward.get("campaign_name") or "Reward"),
                campaign_type=esc(str(reward.get("campaign_type", "")).replace("_", " ").title()),
                reward_type=esc(str(reward.get("reward_type", "")).replace("_", " ").title()),
                value=esc(str(reward.get("reward_value", "0"))),
                currency=esc(str(reward.get("currency", ""))),
                claim_status=esc(str(reward.get("claim_status", "unknown")).replace("_", " ").title()),
                delivery_status=esc(str(reward.get("delivery_status") or "Not applicable").replace("_", " ").title()),
            )
        )

        if reward.get("delivery_product_name"):
            sections.append(
                t(
                    lang,
                    "my_reward_delivery_product",
                    product=esc(str(reward["delivery_product_name"])),
                    quantity=reward.get("delivery_quantity") or 1,
                )
            )

        if reward.get("delivery_status") == "pending":
            sections.append(t(lang, "my_reward_delivery_pending"))

        # Never display delivery credentials or instructions before delivery.
        if reward.get("delivery_status") == "delivered":
            if reward.get("delivery_reference"):
                sections.append(
                    t(
                        lang,
                        "my_reward_delivery_reference",
                        reference=esc(str(reward["delivery_reference"])),
                    )
                )
            if reward.get("delivery_notes"):
                sections.append(
                    t(
                        lang,
                        "my_reward_delivery_notes",
                        notes=esc(str(reward["delivery_notes"])),
                    )
                )
            details = reward.get("delivery_details") or {}
            if details:
                formatted_details = "\n".join(
                    f"{esc(str(key))}: {esc(str(value))}"
                    for key, value in details.items()
                )
                sections.append(
                    t(lang, "my_reward_delivery_details", details=formatted_details)
                )

    await _send(target, "\n\n".join(sections), kb.my_rewards_kb(lang))


async def show_recipients(
    target: Message | CallbackQuery,
    lang: str,
    backend: Backend,
    telegram_id: int,
) -> None:
    try:
        recipients = await backend.saved_recipients(telegram_id)
    except BackendError as exc:
        await _error(target, lang, exc)
        return

    if not recipients:
        await _send(
            target,
            t(lang, "recipients_empty"),
            kb.recipients_kb(lang, []),
        )
        return

    lines = [
        f"• <b>{esc(item['label'])}</b>"
        for item in recipients
    ]
    await _send(
        target,
        t(lang, "recipients_title", items="\n".join(lines)),
        kb.recipients_kb(lang, recipients),
    )


async def show_recipient(
    target: Message | CallbackQuery,
    lang: str,
    backend: Backend,
    telegram_id: int,
    recipient_id: str,
) -> None:
    try:
        recipients = await backend.saved_recipients(telegram_id)
    except BackendError as exc:
        await _error(target, lang, exc)
        return

    recipient = next(
        (item for item in recipients if str(item["id"]) == recipient_id),
        None,
    )
    if recipient is None:
        await _send(target, t(lang, "recipients_not_found"), kb.recipients_kb(lang, recipients))
        return

    details = "\n".join(
        f"• <b>{esc(key)}</b>: {esc(value)}"
        for key, value in recipient.get("recipient_data", {}).items()
    )
    await _send(
        target,
        t(
            lang,
            "recipient_detail",
            label=esc(recipient["label"]),
            details=details,
        ),
        kb.recipient_detail_kb(lang, recipient_id),
    )


@router.callback_query(F.data == "recipient:add")
async def recipient_add_start(
    call: CallbackQuery,
    state: FSMContext,
    store: Store,
) -> None:
    lang = await _lang(store, call.from_user.id)
    await state.clear()
    await state.set_state(Flow.recipient_label)
    await state.update_data(recipient_mode="create")
    await _send(call, t(lang, "recipient_label_prompt"))


@router.callback_query(F.data.startswith("recipient:view:"))
async def recipient_view(
    call: CallbackQuery,
    store: Store,
    backend: Backend,
) -> None:
    lang = await _lang(store, call.from_user.id)
    recipient_id = call.data.split(":", 2)[2]
    await show_recipient(call, lang, backend, call.from_user.id, recipient_id)


@router.callback_query(F.data.startswith("recipient:edit:"))
async def recipient_edit_start(
    call: CallbackQuery,
    state: FSMContext,
    store: Store,
    backend: Backend,
) -> None:
    lang = await _lang(store, call.from_user.id)
    recipient_id = call.data.split(":", 2)[2]
    try:
        recipients = await backend.saved_recipients(call.from_user.id)
    except BackendError as exc:
        await _error(call, lang, exc)
        return

    if not any(str(item["id"]) == recipient_id for item in recipients):
        await _send(call, t(lang, "recipients_not_found"), kb.recipients_kb(lang, recipients))
        return

    await state.clear()
    await state.set_state(Flow.recipient_label)
    await state.update_data(
        recipient_mode="edit",
        recipient_id=recipient_id,
    )
    await _send(call, t(lang, "recipient_label_prompt"))


@router.callback_query(F.data.startswith("recipient:delete:"))
async def recipient_delete_prompt(
    call: CallbackQuery,
    store: Store,
    backend: Backend,
) -> None:
    lang = await _lang(store, call.from_user.id)
    recipient_id = call.data.split(":", 2)[2]
    try:
        recipients = await backend.saved_recipients(call.from_user.id)
    except BackendError as exc:
        await _error(call, lang, exc)
        return

    recipient = next(
        (item for item in recipients if str(item["id"]) == recipient_id),
        None,
    )
    if recipient is None:
        await _send(call, t(lang, "recipients_not_found"), kb.recipients_kb(lang, recipients))
        return

    await _send(
        call,
        t(lang, "recipient_delete_confirm", label=esc(recipient["label"])),
        kb.recipient_delete_kb(lang, recipient_id),
    )


@router.callback_query(F.data.startswith("recipient:confirm_delete:"))
async def recipient_delete_confirm(
    call: CallbackQuery,
    store: Store,
    backend: Backend,
) -> None:
    lang = await _lang(store, call.from_user.id)
    recipient_id = call.data.split(":", 2)[2]
    try:
        await backend.delete_saved_recipient(call.from_user.id, recipient_id)
    except BackendError as exc:
        await _error(call, lang, exc)
        return

    await _send(call, t(lang, "recipient_deleted"))
    await show_recipients(call, lang, backend, call.from_user.id)


@router.callback_query(F.data == "recipient:cancel")
async def recipient_cancel(
    call: CallbackQuery,
    state: FSMContext,
    store: Store,
    backend: Backend,
) -> None:
    await state.clear()
    lang = await _lang(store, call.from_user.id)
    await show_recipients(call, lang, backend, call.from_user.id)


@router.message(Flow.recipient_label, F.text)
async def recipient_got_label(
    message: Message,
    state: FSMContext,
    store: Store,
) -> None:
    lang = await _lang(store, message.from_user.id)
    label = (message.text or "").strip()
    if not label or len(label) > 80:
        await message.answer(t(lang, "recipient_invalid"))
        return

    await state.update_data(recipient_label=label)
    await state.set_state(Flow.recipient_phone)
    await message.answer(t(lang, "recipient_phone_prompt"))


@router.message(Flow.recipient_phone, F.text)
async def recipient_got_phone(
    message: Message,
    state: FSMContext,
    store: Store,
) -> None:
    lang = await _lang(store, message.from_user.id)
    value = (message.text or "").strip()
    if not _valid_ethiopian_phone(value, "phone_number"):
        await message.answer(t(lang, "recipient_phone_invalid"))
        return

    await state.update_data(phone_number=value)
    network = ethiopian_phone_network(value)
    await message.answer(t(lang, "recipient_network_detected", network=network))
    await state.set_state(Flow.recipient_telegram)
    await message.answer(t(lang, "recipient_telegram_prompt"), reply_markup=kb.purchase_back_kb(lang))


@router.message(Flow.recipient_telegram, F.text)
async def recipient_got_telegram(
    message: Message,
    state: FSMContext,
    store: Store,
    backend: Backend,
) -> None:
    lang = await _lang(store, message.from_user.id)
    value = (message.text or "").strip()
    username = value.removeprefix("@") if value != "-" else ""

    if username and not re.fullmatch(r"[A-Za-z0-9_]{5,32}", username):
        await message.answer(t(lang, "recipient_telegram_invalid"))
        return

    data = await state.get_data()
    details = {"phone_number": data["phone_number"]}
    if username:
        details["telegram_username"] = username

    try:
        if data.get("recipient_mode") == "edit":
            await backend.update_saved_recipient(
                message.from_user.id,
                data["recipient_id"],
                label=data["recipient_label"],
                recipient_data=details,
            )
        else:
            await backend.create_saved_recipient(
                message.from_user.id,
                data["recipient_label"],
                details,
            )
    except BackendError as exc:
        await _error(message, lang, exc)
        return

    await state.clear()
    await message.answer(t(lang, "recipient_saved"))
    await show_recipients(message, lang, backend, message.from_user.id)


@router.message(Flow.recipient_label)
@router.message(Flow.recipient_phone)
@router.message(Flow.recipient_telegram)
async def recipient_form_non_text(message: Message, store: Store) -> None:
    lang = await _lang(store, message.from_user.id)
    await message.answer(t(lang, "recipient_invalid"))


async def show_support(target: Message | CallbackQuery, lang: str, backend: Backend, settings: Settings) -> None:
    cap = "30000.00"
    try:
        cap = money((await backend.info())["auto_verify_max_amount"])
    except BackendError:
        pass
    text = t(lang, "support", contact=_support_line(lang, settings), cap=cap)
    await _send(target, text, kb.support_kb(lang, settings.SUPPORT_CONTACT))


async def show_policies(target: Message | CallbackQuery, lang: str) -> None:
    await _send(target, t(lang, "policies"), kb.policies_kb(lang))


async def show_cart(
    target: Message | CallbackQuery,
    lang: str,
    backend: Backend,
    telegram_id: int,
    *,
    state: FSMContext | None = None,
    answer_callback: bool = True,
) -> None:
    async def send_cart(text: str, markup=None) -> None:
        if answer_callback:
            await _send(target, text, markup)
        else:
            await _send(target, text, markup, answer_callback=False)

    async def send_cart_error(exc: Exception) -> None:
        if answer_callback:
            await _error(target, lang, exc)
        else:
            await _error(target, lang, exc, answer_callback=False)
    try:
        cart = await backend.cart(telegram_id)
    except BackendError as exc:
        await send_cart_error(exc)
        return

    items = cart.get("items") or []
    if not items:
        await send_cart(t(lang, "cart_empty"), kb.cart_kb(lang, []))
        return

    lines = []
    for item in items:
        quantity = int(item["quantity"])
        currency = esc(item.get("currency") or cart.get("currency") or "")
        if item.get("pricing_mode") == "usdt":
            amount = Decimal(str(item.get("usdt_amount") or 0))
            rate = Decimal(str(item.get("usdt_rate") or 0))
            payable = Decimal(str(item.get("payable_etb") or item.get("unit_price") or 0))
            amount_text = format(amount, "f")
            if "." in amount_text:
                amount_text = amount_text.rstrip("0").rstrip(".")
            details = (
                f"{custom_emoji(visual_key_for_name(item['product_name'], default='products'))}<b>{esc(item['product_name'])}</b>\n"
                f"{esc(t(lang, 'usdt_amount_label'))}: "
                f"<b>{amount_text} USDT</b>\n"
                f"  {esc(t(lang, 'usdt_rate_label'))}: "
                f"<b>{money(rate)} ETB/USDT</b>\n"
                f"  {esc(t(lang, 'usdt_payable_label'))}: "
                f"<b>{money(payable)} ETB</b>"
            )
        else:
            unit_price = Decimal(str(item["unit_price"]))
            line_total = unit_price * quantity
            if item.get("pricing_mode") == "mobile_card":
                details = (
                    f"{custom_emoji(visual_key_for_name(item['product_name'], default='products'))} <b>{esc(item['product_name'])}</b>"
                    f"  {esc(t(lang, 'mobile_card_face_value'))}: "
                    f"<b>{money(item.get('face_value') or 0)} {currency}</b>\n"
                    f"  {esc(t(lang, 'mobile_card_selling_price'))}: "
                    f"<b>{money(line_total)} {currency}</b>"
                )
            else:
                details = (
                    f"{custom_emoji(visual_key_for_name(item['product_name'], default='products'))} <b>{esc(item['product_name'])}</b>"
                    f"  {quantity} \u00d7 {money(unit_price)} {currency} "
                    f"= <b>{money(line_total)} {currency}</b>"
                )

        if item.get("is_gift"):
            details += f"\n  {custom_emoji('rewards')} <b>{esc(t(lang, 'btn_gift_product'))}</b>"
            for key, value in (item.get("recipient_data") or {}).items():
                details += f"\n  • {esc(key)}: {esc(str(value))}"

        for key, value in (item.get("customer_input") or {}).items():
            input_kind = _input_kind(str(key))
            icon = (
                input_kind
                if input_kind in {"bep20_address", "polygon_address"}
                else "note"
            )
            details += (
                f"\n  {custom_emoji(icon)} {esc(key)}: {esc(str(value))}"
            )

        lines.append(details)

    subtotal = money(cart.get("subtotal_amount", 0))
    currency = esc(cart.get("currency") or "")
    if not currency:
        currency = "—"

    message = t(
        lang,
        "cart_title",
        items="\n\n".join(lines),
        subtotal=subtotal,
        currency=currency,
    )
    data = await state.get_data() if state is not None else {}
    preview = data.get("cart_reward_preview")
    has_usdt_item = any(item.get("pricing_mode") == "usdt" for item in items)
    reward_applied = bool(
        not has_usdt_item
        and data.get("cart_reward_code")
        and preview
        and preview.get("is_valid")
    )
    if reward_applied:
        message += "\n\n" + t(
            lang,
            "cart_reward_preview",
            subtotal=money(preview.get("subtotal_amount", 0)),
            eligible=money(preview.get("eligible_subtotal_amount", 0)),
            discount=money(preview.get("discount_amount", 0)),
            total=money(preview.get("total_amount", 0)),
            currency=esc(preview.get("currency") or currency),
        )
    await send_cart(
        message,
        kb.cart_kb(lang, items, reward_applied=reward_applied),
    )


# ------------------------------------------------------------------ browsing
async def show_shop(target: Message | CallbackQuery, lang: str, backend: Backend) -> None:
    try:
        categories = await backend.categories()
    except BackendError as exc:
        await _error(target, lang, exc)
        return
    if not categories:
        await _send(target, t(lang, "shop_empty"), kb.back_menu_kb(lang))
        return
    await _send(target, t(lang, "shop_title"), kb.categories_kb(lang, categories))


async def _available_product_groups(backend: Backend) -> list[tuple[str, list[dict]]]:
    """Fetch the category tree and collect products with unreserved stock."""
    groups: list[tuple[str, list[dict]]] = []
    seen_products: set[str] = set()

    async def visit(category: dict, parents: tuple[str, ...] = ()) -> None:
        detail = await backend.category(str(category["id"]))
        path = parents + (str(detail["name"]),)
        available = []

        for product in detail.get("products", []):
            product_id = str(product.get("id"))
            quantity = Decimal(str(product.get("available_quantity") or 0))
            if quantity > 0 and product_id not in seen_products:
                seen_products.add(product_id)
                available.append(product)

        if available:
            groups.append((" › ".join(path), available))

        for child in detail.get("children", []):
            await visit(child, path)

    for category in await backend.categories():
        await visit(category)

    return groups


@router.callback_query(F.data == "shop:available")
async def show_available_products(
    call: CallbackQuery, store: Store, backend: Backend
) -> None:
    lang = await _lang(store, call.from_user.id)
    try:
        groups = await _available_product_groups(backend)
    except BackendError as exc:
        await _error(call, lang, exc)
        return

    if not any(products for _, products in groups):
        await _send(call, t(lang, "available_products_empty"), kb.available_products_kb(lang))
        return

    if not isinstance(call.message, Message):
        await call.answer()
        return

    try:
        image_pages = render_catalog_images(groups, lang)
        if not image_pages:
            await _send(
                call,
                t(lang, "available_products_empty"),
                kb.available_products_kb(lang),
            )
            return

        await call.message.answer_photo(
            BufferedInputFile(
                image_pages[0],
                filename="available-products-1.png",
            ),
            reply_markup=kb.available_products_kb(lang),
        )

        try:
            await call.message.delete()
        except Exception:
            log.warning(
                "Could not delete the original available-products menu",
                exc_info=True,
            )

        for index, image_bytes in enumerate(image_pages[1:], start=2):
            await call.message.answer_photo(
                BufferedInputFile(
                    image_bytes,
                    filename=f"available-products-{index}.png",
                ),
            )
    except Exception:
        log.exception("Could not generate or send the available-products images")
    finally:
        await call.answer()


@router.callback_query(F.data.startswith("cat:"))
async def open_category(call: CallbackQuery, store: Store, backend: Backend) -> None:
    await call.answer()
    lang = await _lang(store, call.from_user.id)
    try:
        detail = await backend.category(call.data[4:])
    except BackendError as exc:
        await _error(call, lang, exc, answer_callback=False)
        return
    main_category_name = detail["name"]
    if detail.get("parent_id"):
        try:
            parent_detail = await backend.category(str(detail["parent_id"]))
            main_category_name = parent_detail["name"]
        except BackendError:
            log.warning("Could not load parent category %s", detail["parent_id"])

    category_text = t(
        lang, "category_title",
        icon=custom_emoji(visual_key_for_name(detail["name"], default="categories")),
        name=esc(detail["name"]),
        description=render_product_description(detail.get("description")),
    )
    if not detail.get("description"):
        category_text = category_text.replace("\\n<i></i>\\n\\n", "\\n")
    text = _tidy(category_text)
    if not (detail["children"] or detail["products"]):
        text += "\n\n" + t(lang, "category_empty")
    await _send(
        call,
        text,
        kb.category_kb(lang, detail, main_category_name),
        answer_callback=False,
    )


async def _show_product_card(
    target: Message | CallbackQuery,
    lang: str,
    backend: Backend,
    product_id: str,
) -> None:
    try:
        product = await backend.product(product_id)
    except BackendError as exc:
        await _error(target, lang, exc)
        return

    product_icon = visual_key_for_name(product["name"], default="products")
    icon_markup = custom_emoji(product_icon)

    if product_icon == "products" and product.get("category_id"):
        try:
            category_detail = await backend.category(str(product["category_id"]))
            category_icon = visual_key_for_name(
                category_detail["name"], default="categories"
            )
            icon_keys = [category_icon]
            icon_markup = custom_emoji(category_icon)

            if category_detail.get("parent_id"):
                parent_detail = await backend.category(
                    str(category_detail["parent_id"])
                )
                parent_icon = visual_key_for_name(
                    parent_detail["name"], default="categories"
                )
                if parent_icon not in icon_keys:
                    icon_keys.insert(0, parent_icon)

                icon_markup = "".join(custom_emoji(key) for key in icon_keys)
        except BackendError:
            log.warning(
                "Could not load category emoji for product %s",
                product_id,
            )

    text = _tidy(t(
        lang, "product_card",
        icon=icon_markup,
        name=format_product_name(product["name"]),
        description=render_product_description(product.get("description")),
        price=(
            "50+ ETB"
            if product.get("pricing_mode") == "mobile_card"
            else (
                f"{money(product.get('usdt_rate') or 0)} ETB/USDT"
                if product.get("pricing_mode") == "usdt"
                else f"{product_money(product['price'])} ETB"
            )
        ),
        availability=(
            t(
                lang,
                "usdt_amount_available",
                amount=_format_usdt_amount(product.get("available_quantity") or 0),
            )
            if product.get("pricing_mode") == "usdt"
            and Decimal(str(product.get("available_quantity") or 0)) > 0
            else (
                t(
                    lang,
                    "stock_available",
                    quantity=_format_stock_quantity(product["available_quantity"]),
                )
                if Decimal(str(product.get("available_quantity") or 0)) > 0
                else t(lang, "stock_unavailable")
            )
        ),
    ))
    await _send(target, text, kb.product_kb(lang, product))


@router.callback_query(F.data.startswith("prod:"))
async def open_product(call: CallbackQuery, store: Store, backend: Backend) -> None:
    lang = await _lang(store, call.from_user.id)
    await _show_product_card(call, lang, backend, call.data[5:])


# ------------------------------------------------------------------ ordering
async def _ask_field(
    target: Message | CallbackQuery,
    lang: str,
    field: dict,
    *,
    usdt_network: str | None = None,
    allow_network_switch: bool = False,
) -> None:
    input_kind = _input_kind(
        str(field.get("key", "")), str(field.get("type", ""))
    )
    is_crypto = input_kind in {"bep20_address", "polygon_address"}

    if usdt_network and is_crypto:
        prompt = t(lang, f"usdt_address_prompt_{usdt_network}")
        prompt += f"\n\n{t(lang, 'crypto_address_caution')}"
        markup = (
            kb.usdt_address_network_kb(lang, usdt_network)
            if allow_network_switch
            else None
        )
    else:
        key = "ask_field" if field.get("required", True) else "ask_field_optional"
        prompt = t(lang, key, label=esc(field.get("label") or field["key"]))
        if is_crypto:
            prompt += f"\n\n{t(lang, 'crypto_address_caution')}"
        markup = None if is_crypto else kb.purchase_back_kb(lang)

    await _send(target, prompt, markup)


async def _show_confirm(target: Message | CallbackQuery, state: FSMContext, lang: str) -> None:
    await state.update_data(purchase_stage="confirmation")
    data = await state.get_data()
    details = ""

    if data.get("is_gift"):
        details += f"\n{custom_emoji('rewards')} <b>{esc(t(lang, 'btn_gift_product'))}</b>"
        if data.get("gift_recipient_label"):
            details += f"\n{custom_emoji('profile')} {esc(data['gift_recipient_label'])}"
        for key, value in data.get("gift_display_data", {}).items():
            if _input_kind(str(key)) not in {
                "phone_number",
                "recipient_phone",
                "ethio_telecom_phone_number",
                "safaricom_phone_number",
            }:
                details += f"\n{chr(0x2022)} {esc(key)}: {esc(value)}"

    answers = data.get("answers", {})
    fields = data.get("fields") or []
    phone_kinds = {
        "phone_number",
        "recipient_phone",
        "ethio_telecom_phone_number",
        "safaricom_phone_number",
    }

    phone_value = None
    if data.get("is_gift"):
        recipient_data = (
            data.get("recipient_data")
            or data.get("gift_display_data")
            or {}
        )
        for key, value in recipient_data.items():
            if (
                _input_kind(str(key)) in phone_kinds
                and str(value or "").strip()
            ):
                phone_value = str(value).strip()
                break
    else:
        for field in fields:
            key = str(field.get("key", ""))
            kind = _input_kind(key, str(field.get("type", "")))
            value = str(answers.get(key) or "").strip()
            if kind in phone_kinds and value:
                phone_value = value
                break

        if not phone_value:
            phone_value = str(data.get("profile_phone") or "").strip() or None

    if phone_value:
        details += (
            f"\n{custom_emoji('profile')} "
            f"{esc(t(lang, 'review_phone'))}: "
            f"<code>{esc(phone_value)}</code>"
        )

    pricing_mode = data.get("pricing_mode")
    if pricing_mode == "usdt":
        usdt_amount = Decimal(str(data["usdt_amount"]))
        usdt_rate = Decimal(str(data["usdt_rate"]))
        payable_etb = (usdt_amount * usdt_rate).to_integral_value(
            rounding=ROUND_CEILING
        )
        confirm_price = payable_etb
        amount_text = format(usdt_amount, "f")
        if "." in amount_text:
            amount_text = amount_text.rstrip("0").rstrip(".")
        details += (
            f"\n{custom_emoji('money')} "
            f"{esc(t(lang, 'usdt_amount_label'))}: "
            f"<b>{amount_text} USDT</b>"
            f"\n{custom_emoji('money')} "
            f"{esc(t(lang, 'usdt_rate_label'))}: "
            f"<b>{money(usdt_rate)} ETB/USDT</b>"
            f"\n{custom_emoji('money')} "
            f"{esc(t(lang, 'usdt_payable_label'))}: "
            f"<b>{money(payable_etb)} ETB</b>"
        )
        confirm_price = payable_etb
    else:
        confirm_price = Decimal(str(data["price"]))
    value_price = confirm_price
    if pricing_mode == "mobile_card":
        face_value = Decimal(str(data["face_value"]))
        discount = Decimal(str(data["discount_percent"]))
        confirm_price = (
            face_value * (Decimal(1) - discount / Decimal(100))
        ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        value_price = face_value
        discount_amount = face_value - confirm_price
        details += (
            f"\n{custom_emoji('money')} "
            f"{esc(t(lang, 'review_value'))}: "
            f"{money(value_price)} ETB"
            f"\n{custom_emoji('money')} "
            f"{esc(t(lang, 'review_discount'))}: "
            f"-{money(discount_amount)} ETB"
        )
    elif pricing_mode != "usdt":
        details += (
            f"\n{custom_emoji('money')} "
            f"{esc(t(lang, 'review_value'))}: "
            f"{money(value_price)} ETB"
        )

    for field in fields:
        key = str(field.get("key", ""))
        kind = _input_kind(key, str(field.get("type", "")))
        value = str(answers.get(key) or "").strip()

        if kind in phone_kinds or not value:
            continue

        icon = kind if kind in {"bep20_address", "polygon_address"} else "note"
        details += (
            f"\n{custom_emoji(icon)} "
            f"{esc(field.get('label') or field['key'])}: "
            f"{esc(value)}"
        )

    if pricing_mode == "usdt":
        details += "\n\nNeed help? Contact @brocodep2p"

    text = t(
        lang, "confirm_order",
        icon=custom_emoji(visual_key_for_name(data["product_name"], default="products")),
        name=format_product_name(data["product_name"]),
        price=money(confirm_price), details=details,
    )

    preview = data.get("buy_now_reward_preview")
    reward_applied = bool(
        pricing_mode != "usdt"
        and data.get("buy_now_reward_code")
        and preview
        and preview.get("is_valid")
    )
    if reward_applied:
        text += "\n\n" + t(
            lang,
            "cart_reward_preview",
            subtotal=money(preview.get("subtotal_amount", 0)),
            eligible=money(preview.get("eligible_subtotal_amount", 0)),
            discount=money(preview.get("discount_amount", 0)),
            total=money(preview.get("total_amount", 0)),
            currency=esc(preview.get("currency") or ""),
        )

    await _send(
        target,
        text,
        kb.purchase_method_kb(
            lang,
            reward_applied=reward_applied,
            allow_reward=pricing_mode != "usdt",
        ),
    )


async def _start_product_fields(
    target: Message | CallbackQuery,
    state: FSMContext,
    lang: str,
) -> None:
    data = await state.get_data()
    fields = data.get("fields", [])
    answers = dict(data.get("answers", {}))
    skipped_fields = set(data.get("skipped_fields", []))

    crypto_fields = {}
    for field in fields:
        key = str(field.get("key", ""))
        kind = _input_kind(key, str(field.get("type", "")))

        if (
            kind in {"phone_number", "ethio_telecom_phone_number", "safaricom_phone_number"}
            and key in answers
            and not _valid_ethiopian_phone(str(answers[key]), kind)
        ):
            answers.pop(key, None)

        if kind in {"bep20_address", "polygon_address"}:
            crypto_fields[kind] = key
            if key in answers and not re.fullmatch(
                r"0x[a-fA-F0-9]{40}", str(answers[key])
            ):
                answers.pop(key, None)

    is_usdt = data.get("pricing_mode") == "usdt"
    selected_network = None
    allow_network_switch = False

    if is_usdt and crypto_fields:
        valid_addresses = {
            kind: key
            for kind, key in crypto_fields.items()
            if re.fullmatch(r"0x[a-fA-F0-9]{40}", str(answers.get(key, "")))
        }

        if valid_addresses:
            selected_network = (
                "bep20" if "bep20_address" in valid_addresses else "polygon"
            )
            selected_kind = (
                "bep20_address"
                if selected_network == "bep20"
                else "polygon_address"
            )

            for kind, key in crypto_fields.items():
                if kind != selected_kind and key not in answers:
                    skipped_fields.add(key)
                elif key in answers:
                    skipped_fields.discard(key)
        else:
            selected_network = data.get("usdt_address_network") or "bep20"
            selected_kind = (
                "bep20_address"
                if selected_network == "bep20"
                else "polygon_address"
            )

            if selected_kind not in crypto_fields:
                selected_kind = (
                    "bep20_address"
                    if "bep20_address" in crypto_fields
                    else "polygon_address"
                )
                selected_network = (
                    "bep20" if selected_kind == "bep20_address" else "polygon"
                )

            selected_key = crypto_fields[selected_kind]

            for kind, key in crypto_fields.items():
                if kind != selected_kind and key not in answers:
                    skipped_fields.add(key)

            allow_network_switch = (
                len(crypto_fields) == 2
                and selected_key not in skipped_fields
                and selected_key not in answers
            )

        await state.update_data(
            usdt_address_network=selected_network,
            usdt_address_autoselected=bool(valid_addresses),
        )

    await state.update_data(
        answers=answers,
        skipped_fields=list(skipped_fields),
    )

    has_bep20 = any(
        _input_kind(str(field.get("key", "")), str(field.get("type", "")))
        == "bep20_address"
        and re.fullmatch(
            r"0x[a-fA-F0-9]{40}",
            str(answers.get(str(field.get("key", "")), "")),
        )
        for field in fields
    )

    index = next(
        (
            i for i, field in enumerate(fields)
            if str(field.get("key", "")) not in answers
            and str(field.get("key", "")) not in skipped_fields
            and not (
                not is_usdt
                and has_bep20
                and _input_kind(
                    str(field.get("key", "")), str(field.get("type", ""))
                ) == "polygon_address"
            )
        ),
        len(fields),
    )
    await state.update_data(index=index)

    if index < len(fields):
        await state.update_data(purchase_stage="product_fields")
        await state.set_state(Flow.field)

        field = fields[index]
        kind = _input_kind(
            str(field.get("key", "")), str(field.get("type", ""))
        )
        network = (
            selected_network
            if is_usdt and kind in {"bep20_address", "polygon_address"}
            else None
        )

        if network:
            await _ask_field(
                target,
                lang,
                field,
                usdt_network=network,
                allow_network_switch=allow_network_switch,
            )
        else:
            await _ask_field(target, lang, field)
    else:
        await state.set_state(None)
        await _show_confirm(target, state, lang)


@router.callback_query(F.data.startswith("usdtaddr:"))
async def usdt_address_network_callback(
    call: CallbackQuery,
    state: FSMContext,
    store: Store,
) -> None:
    lang = await _lang(store, call.from_user.id)

    if await state.get_state() != Flow.field.state:
        await call.answer()
        return

    data = await state.get_data()
    if data.get("pricing_mode") != "usdt":
        await call.answer()
        return

    target_network = call.data.split(":", 1)[1]
    if target_network not in {"bep20", "polygon"}:
        await call.answer()
        return

    fields = data.get("fields", [])
    target_kind = (
        "bep20_address" if target_network == "bep20" else "polygon_address"
    )
    other_kind = (
        "polygon_address" if target_network == "bep20" else "bep20_address"
    )
    field_keys = {
        _input_kind(str(field.get("key", "")), str(field.get("type", ""))):
        str(field.get("key", ""))
        for field in fields
    }

    target_key = field_keys.get(target_kind)
    if not target_key:
        await call.answer()
        return

    answers = dict(data.get("answers", {}))
    skipped_fields = set(data.get("skipped_fields", []))
    skipped_fields.discard(target_key)

    other_key = field_keys.get(other_kind)
    if other_key and other_key not in answers:
        skipped_fields.add(other_key)

    await state.update_data(
        usdt_address_network=target_network,
        usdt_address_autoselected=False,
        skipped_fields=list(skipped_fields),
    )
    await _start_product_fields(call, state, lang)


@router.callback_query(F.data == "purchase:back")
async def purchase_back(
    call: CallbackQuery,
    state: FSMContext,
    store: Store,
    backend: Backend,
) -> None:
    lang = await _lang(store, call.from_user.id)
    data = await state.get_data()
    current = await state.get_state()

    if current == Flow.usdt_amount.state:
        if data.get("usdt_action") == "cart_edit":
            await state.clear()
            await show_cart(call, lang, backend, call.from_user.id, state=state)
        else:
            await state.update_data(usdt_amount=None, usdt_preview_payable=None)
            await state.set_state(None)
            await _show_product_card(call, lang, backend, str(data["product_id"]))
        return

    if current == Flow.mobile_card_amount.state:
        if data.get("mobile_card_action") == "cart_edit":
            await state.clear()
            await show_cart(call, lang, backend, call.from_user.id, state=state)
        else:
            await state.update_data(face_value=None)
            await state.set_state(None)
            await _show_product_card(call, lang, backend, str(data["product_id"]))
        return

    async def show_recipient_choices() -> None:
        try:
            recipients = await backend.saved_recipients(call.from_user.id)
        except BackendError as exc:
            await _error(call, lang, exc)
            return
        await state.update_data(purchase_stage="recipient_selection")
        await state.set_state(None)
        await _send(
            call,
            t(lang, "recipients_title", items=""),
            kb.gift_recipient_kb(lang, recipients),
        )

    # Move backwards through the manually entered recipient details.
    recipient_steps = {
        Flow.gift_telegram.state: (
            Flow.gift_phone,
            "recipient_phone_prompt",
        ),
    }
    if data.get("purchase_stage") == "recipient_selection":
        await state.set_state(None)
        await _show_product_card(call, lang, backend, str(data["product_id"]))
        return

    if current == Flow.gift_phone.state:
        await show_recipient_choices()
        return

    if current in recipient_steps:
        previous_state, prompt_key = recipient_steps[current]
        await state.set_state(previous_state)
        await _send(call, t(lang, prompt_key), kb.purchase_back_kb(lang))
        return

    fields = data.get("fields", [])
    answers = dict(data.get("answers", {}))

    if current == Flow.field.state:
        # The current field has not been answered yet. Reopen the previous one.
        index = int(data.get("index", 0))
        if index > 0:
            previous_index = index - 1
            previous_key = fields[previous_index]["key"]
            answers.pop(previous_key, None)
            await state.update_data(answers=answers, index=previous_index)
            await state.set_state(Flow.field)
            await _ask_field(call, lang, fields[previous_index])
            return

        # First product question: return to recipient selection for gifts,
        # otherwise return to the product card.
        if data.get("is_gift"):
            await show_recipient_choices()
        else:
            await state.set_state(None)
            await _show_product_card(call, lang, backend, str(data["product_id"]))
        return

    # Confirmation screen: reopen the last product field for editing.
    if fields:
        previous_index = len(fields) - 1
        previous_key = fields[previous_index]["key"]
        answers.pop(previous_key, None)
        await state.update_data(answers=answers, index=previous_index)
        await state.set_state(Flow.field)
        await _ask_field(call, lang, fields[previous_index])
        return

    # No product fields to edit. A gift can still change its recipient.
    if data.get("is_gift") and data.get("recipient_data"):
        await show_recipient_choices()
    elif data.get("product_id"):
        await state.set_state(None)
        await _show_product_card(call, lang, backend, str(data["product_id"]))
    else:
        await state.clear()
        await _send(call, t(lang, "session_expired"), kb.back_menu_kb(lang))


@router.callback_query(
    F.data.startswith("purchase:me:")
    | F.data.startswith("purchase:gift:")
    | F.data.startswith("buy:")
)
async def purchase_start(
    call: CallbackQuery,
    state: FSMContext,
    store: Store,
    backend: Backend,
) -> None:
    lang = await _lang(store, call.from_user.id)
    if call.data.startswith("buy:"):
        method, product_id = "me", call.data.split(":", 1)[1]
    else:
        method, product_id = call.data.split(":", 2)[1:]

    try:
        product = await backend.product(product_id)
    except BackendError as exc:
        await _error(call, lang, exc)
        return

    try:
        available_quantity = Decimal(str(product.get("available_quantity") or 0))
    except InvalidOperation:
        available_quantity = Decimal(0)
    if available_quantity <= 0:
        await _send(call, t(lang, "stock_unavailable"), kb.back_menu_kb(lang))
        return

    if product.get("pricing_mode") == "usdt" and method == "gift":
        await _send(call, t(lang, "usdt_gift_unavailable"), kb.product_kb(lang, product))
        return

    await state.clear()
    fields = product.get("input_fields") or []
    await state.update_data(
        product_id=product["id"],
        product_name=product["name"],
        category_id=product.get("category_id"),
        price=(str(product["price"]) if product.get("price") is not None else None),
        usdt_rate=(str(product["usdt_rate"]) if product.get("usdt_rate") is not None else None),
        pricing_mode=product.get("pricing_mode", "fixed"),
        discount_percent=str(product.get("discount_percent", "20.00")),
        fields=fields,
        answers={},
        skipped_fields=[],
        index=0,
        is_gift=method == "gift",
        purchase_mode=None,
    )

    if product.get("pricing_mode") == "mobile_card":
        if method == "gift":
            await _send(
                call,
                t(lang, "mobile_card_gift_unavailable"),
                kb.product_kb(lang, product),
            )
            return
        await state.set_state(Flow.mobile_card_amount)
        await _send(
            call,
            t(lang, "mobile_card_amount_prompt"),
            kb.purchase_back_kb(lang),
        )
        return

    if method == "gift":
        try:
            await _ensure_customer(backend, call.from_user)
            recipients = await backend.saved_recipients(call.from_user.id)
        except BackendError as exc:
            await _error(call, lang, exc)
            return

        await state.update_data(purchase_stage="recipient_selection")
        await _send(call, t(lang, "recipients_title", items=""), kb.gift_recipient_kb(lang, recipients))
        return

    try:
        await _ensure_customer(backend, call.from_user)
        profile = await backend.profile(call.from_user.id)
    except BackendError as exc:
        await _error(call, lang, exc)
        return

    profile_phone = profile.get("phone")
    profile_phone_kind = (
        "phone_number"
        if profile_phone
        and _valid_ethiopian_phone(str(profile_phone), "customer_phone")
        else None
    )
    profile_data = {
        **({profile_phone_kind: str(profile_phone)} if profile_phone_kind else {}),
        "telegram_username": call.from_user.username,
        "bep20_address": profile.get("bep20_address"),
        "polygon_address": profile.get("polygon_address"),
    }
    answers = _autofill_product_answers(
        fields, {}, profile_data, source="profile"
    )
    await state.update_data(
        profile_phone=(str(profile_phone) if profile_phone_kind else None),
        answers=answers,
        autofilled_keys=_autofilled_product_keys(
            fields, profile_data, source="profile"
        ),
    )
    if product.get("pricing_mode") == "usdt":
        await state.update_data(usdt_mode="usdt", usdt_action=None)
        await state.set_state(Flow.usdt_amount)
        await _send(
            call,
            t(lang, "usdt_amount_prompt"),
            kb.usdt_amount_kb(lang, "usdt"),
        )
        return
    await _start_product_fields(call, state, lang)


@router.callback_query(F.data.startswith("gift:recipient:"))
async def gift_select_recipient(
    call: CallbackQuery,
    state: FSMContext,
    store: Store,
    backend: Backend,
) -> None:
    lang = await _lang(store, call.from_user.id)
    recipient_id = call.data.split(":", 2)[2]

    try:
        recipients = await backend.saved_recipients(call.from_user.id)
    except BackendError as exc:
        await _error(call, lang, exc)
        return

    recipient = next(
        (item for item in recipients if str(item["id"]) == recipient_id),
        None,
    )
    if recipient is None:
        await _send(call, t(lang, "recipients_not_found"), kb.gift_recipient_kb(lang, recipients))
        return

    data = await state.get_data()
    recipient_data = recipient.get("recipient_data", {})
    fields = data.get("fields", [])
    answers = dict(data.get("answers", {}))
    for key in data.get("autofilled_keys", []):
        answers.pop(key, None)
    answers = _autofill_product_answers(fields, answers, recipient_data)
    await state.update_data(
        saved_recipient_id=recipient_id,
        recipient_data=recipient_data,
        gift_recipient_label=recipient["label"],
        gift_display_data=recipient_data,
        answers=answers,
        autofilled_keys=_autofilled_product_keys(fields, recipient_data),
    )
    await _start_product_fields(call, state, lang)


@router.callback_query(F.data == "gift:enter")
async def gift_enter_recipient(
    call: CallbackQuery,
    state: FSMContext,
    store: Store,
) -> None:
    lang = await _lang(store, call.from_user.id)
    await state.update_data(saved_recipient_id=None, purchase_stage="manual_recipient")
    await state.set_state(Flow.gift_phone)
    await _send(call, t(lang, "recipient_phone_prompt"), kb.purchase_back_kb(lang))


@router.message(Flow.gift_phone, F.text)
async def gift_got_phone(
    message: Message,
    state: FSMContext,
    store: Store,
) -> None:
    lang = await _lang(store, message.from_user.id)
    value = (message.text or "").strip()
    if not _valid_ethiopian_phone(value, "phone_number"):
        await message.answer(t(lang, "recipient_phone_invalid"))
        return

    await state.update_data(gift_phone_number=value)
    network = ethiopian_phone_network(value)
    await message.answer(t(lang, "recipient_network_detected", network=network))
    await state.set_state(Flow.gift_telegram)
    await message.answer(
        t(lang, "recipient_telegram_prompt"),
        reply_markup=kb.purchase_back_kb(lang),
    )


@router.message(Flow.gift_telegram, F.text)
async def gift_got_telegram(
    message: Message,
    state: FSMContext,
    store: Store,
) -> None:
    lang = await _lang(store, message.from_user.id)
    value = (message.text or "").strip()
    username = value.removeprefix("@") if value != "-" else ""

    if username and not re.fullmatch(r"[A-Za-z0-9_]{5,32}", username):
        await message.answer(t(lang, "recipient_telegram_invalid"))
        return

    data = await state.get_data()
    recipient_data = {"phone_number": data["gift_phone_number"]}
    if username:
        recipient_data["telegram_username"] = username

    fields = data.get("fields", [])
    answers = dict(data.get("answers", {}))
    for key in data.get("autofilled_keys", []):
        answers.pop(key, None)
    answers = _autofill_product_answers(fields, answers, recipient_data)
    await state.update_data(
        recipient_data=recipient_data,
        gift_display_data=recipient_data,
        gift_recipient_label=None,
        saved_recipient_id=None,
        answers=answers,
        autofilled_keys=_autofilled_product_keys(fields, recipient_data),
    )
    await _start_product_fields(message, state, lang)


@router.message(Flow.mobile_card_amount, F.text)
async def mobile_card_amount_message(
    message: Message,
    state: FSMContext,
    store: Store,
    backend: Backend,
) -> None:
    lang = await _lang(store, message.from_user.id)
    data = await state.get_data()
    raw = (message.text or "").strip()

    if not raw.isascii() or not raw.isdigit():
        await _send(
            message,
            t(lang, "mobile_card_amount_invalid"),
            kb.purchase_back_kb(lang),
        )
        return

    face_value = int(raw)
    if face_value < 50 or face_value > 2_147_483_647:
        await _send(
            message,
            t(lang, "mobile_card_amount_invalid"),
            kb.purchase_back_kb(lang),
        )
        return

    if data.get("mobile_card_action") == "cart_edit":
        try:
            await backend.update_cart_item(
                message.from_user.id,
                str(data["cart_item_id"]),
                quantity=1,
                face_value=face_value,
            )
            await state.clear()
            await show_cart(
                message, lang, backend, message.from_user.id, state=state
            )
        except BackendError as exc:
            if exc.status == 409:
                await _send(
                    message,
                    t(lang, "cart_stock_changed"),
                    kb.purchase_back_kb(lang),
                )
            else:
                await _error(message, lang, exc)
        return

    try:
        product = await backend.product(str(data["product_id"]))
    except BackendError as exc:
        await _error(message, lang, exc)
        return

    if product.get("pricing_mode") != "mobile_card" or product.get("currency") != "ETB":
        await state.clear()
        await _send(message, t(lang, "session_expired"), kb.back_menu_kb(lang))
        return

    if Decimal(face_value) > Decimal(str(product.get("available_quantity", 0))):
        await _send(
            message,
            t(lang, "stock_unavailable"),
            kb.purchase_back_kb(lang),
        )
        return

    await state.update_data(
        face_value=face_value,
        price=str(product["price"]),
        discount_percent=str(product.get("discount_percent", "20.00")),
        pricing_mode="mobile_card",
    )

    try:
        await _ensure_customer(backend, message.from_user)
        profile = await backend.profile(message.from_user.id)
    except BackendError as exc:
        await _error(message, lang, exc)
        return

    profile_phone = profile.get("phone")
    profile_phone_kind = (
        "phone_number"
        if profile_phone
        and _valid_ethiopian_phone(str(profile_phone), "customer_phone")
        else None
    )
    profile_data = {
        **({profile_phone_kind: str(profile_phone)} if profile_phone_kind else {}),
        "telegram_username": message.from_user.username,
        "bep20_address": profile.get("bep20_address"),
        "polygon_address": profile.get("polygon_address"),
    }
    fields = data.get("fields") or product.get("input_fields") or []
    answers = _autofill_product_answers(
        fields, {}, profile_data, source="profile"
    )
    await state.update_data(
        fields=fields,
        profile_phone=(str(profile_phone) if profile_phone_kind else None),
        answers=answers,
        skipped_fields=[],
        index=0,
        autofilled_keys=_autofilled_product_keys(
            fields, profile_data, source="profile"
        ),
    )
    await _start_product_fields(message, state, lang)


@router.callback_query(F.data.startswith("usdtmode:"))
async def usdt_mode_callback(
    call: CallbackQuery,
    state: FSMContext,
    store: Store,
) -> None:
    lang = await _lang(store, call.from_user.id)
    if await state.get_state() != Flow.usdt_amount.state:
        await call.answer()
        return

    mode = call.data.split(":", 1)[1]
    if mode not in {"usdt", "budget"}:
        await call.answer()
        return

    await state.update_data(usdt_mode=mode)
    prompt_key = "usdt_amount_prompt" if mode == "usdt" else "usdt_budget_prompt"
    await _send(call, t(lang, prompt_key), kb.usdt_amount_kb(lang, mode))
    await call.answer()


def _format_stock_quantity(value: object) -> str:
    return str(int(Decimal(str(value or 0))))

def _format_usdt_amount(value: object) -> str:
    amount = Decimal(str(value or 0))
    rendered = format(amount, "f")
    if "." in rendered:
        rendered = rendered.rstrip("0").rstrip(".")
    return rendered


@router.message(Flow.usdt_amount, F.text)
async def usdt_amount_message(
    message: Message,
    state: FSMContext,
    store: Store,
    backend: Backend,
) -> None:
    lang = await _lang(store, message.from_user.id)
    data = await state.get_data()
    raw = (message.text or "").strip()
    mode = data.get("usdt_mode") or "usdt"

    if mode == "budget":
        valid = raw.isascii() and raw.isdigit() and int(raw or "0") > 0
        if not valid:
            await _send(
                message,
                t(lang, "usdt_budget_invalid"),
                kb.usdt_amount_kb(lang, mode),
            )
            return
        budget = Decimal(raw)
    else:
        pieces = raw.split(".")
        valid = (
            raw.isascii()
            and len(pieces) <= 2
            and pieces[0].isdigit()
            and (len(pieces) == 1 or (pieces[1].isdigit() and 1 <= len(pieces[1]) <= 6))
        )
        if not valid:
            await _send(
                message,
                t(lang, "usdt_amount_invalid"),
                kb.usdt_amount_kb(lang, mode),
            )
            return
        try:
            requested_amount = Decimal(raw)
        except InvalidOperation:
            requested_amount = Decimal(0)
        if requested_amount < Decimal(1):
            await _send(
                message,
                t(lang, "usdt_amount_invalid"),
                kb.usdt_amount_kb(lang, mode),
            )
            return

    try:
        product = await backend.product(str(data["product_id"]))
    except BackendError as exc:
        await _error(message, lang, exc)
        return

    if product.get("pricing_mode") != "usdt" or product.get("currency") != "ETB":
        await state.clear()
        await _send(message, t(lang, "session_expired"), kb.back_menu_kb(lang))
        return

    try:
        rate = Decimal(str(product.get("usdt_rate")))
        if not rate.is_finite() or rate <= 0:
            raise InvalidOperation
    except (InvalidOperation, TypeError, ValueError):
        await _send(
            message,
            t(lang, "session_expired"),
            kb.back_menu_kb(lang),
        )
        return

    if mode == "budget":
        requested_amount = (budget / rate).quantize(
            Decimal("0.000001"), rounding=ROUND_DOWN
        )
        if requested_amount < Decimal(1):
            await _send(
                message,
                t(lang, "usdt_minimum_not_met"),
                kb.usdt_amount_kb(lang, mode),
            )
            return

    payable = (requested_amount * rate).to_integral_value(rounding=ROUND_CEILING)
    if mode == "budget" and payable > budget:
        await _send(
            message,
            t(lang, "usdt_minimum_not_met"),
            kb.usdt_amount_kb(lang, mode),
        )
        return

    amount_text = _format_usdt_amount(requested_amount)
    if data.get("usdt_action") == "cart_edit":
        try:
            await backend.update_cart_item(
                message.from_user.id,
                str(data["cart_item_id"]),
                quantity=1,
                usdt_amount=amount_text,
            )
        except BackendError as exc:
            if exc.status == 409:
                await _send(
                    message,
                    t(lang, "usdt_stock_unavailable"),
                    kb.usdt_amount_kb(lang, mode),
                )
            else:
                await _error(message, lang, exc)
            return

        await state.clear()
        await show_cart(message, lang, backend, message.from_user.id, state=state)
        return

    await state.update_data(
        usdt_amount=amount_text,
        usdt_rate=str(rate),
        usdt_preview_payable=str(payable),
        price=None,
        pricing_mode="usdt",
    )
    await _start_product_fields(message, state, lang)


@router.message(Flow.field, F.text)
async def got_field(message: Message, state: FSMContext, store: Store) -> None:
    lang = await _lang(store, message.from_user.id)
    data = await state.get_data()
    fields, index = data["fields"], data["index"]
    field = fields[index]
    value = (message.text or "").strip()

    answers = dict(data["answers"])
    skipped_fields = set(data.get("skipped_fields", []))
    field_key = str(field.get("key", ""))
    input_kind = _input_kind(
        field_key, str(field.get("type", ""))
    )
    if value in {"#", "*"}:
        if field.get("required", True):
            await message.answer(t(lang, "field_invalid"))
            return
        answers.pop(field_key, None)
        skipped_fields.add(field_key)
    elif not value or len(value) > 100:
        await message.answer(t(lang, "field_invalid"))
        return
    elif input_kind in {"bep20_address", "polygon_address"} and not re.fullmatch(
        r"0x[a-fA-F0-9]{40}", value
    ):
        await message.answer(t(lang, "crypto_address_invalid"))
        return
    elif input_kind in {"phone_number", "ethio_telecom_phone_number", "safaricom_phone_number"} and not (
        _valid_ethiopian_phone(value, input_kind)
    ):
        await message.answer(t(lang, "recipient_phone_invalid"))
        return
    else:
        answers[field_key] = value
        skipped_fields.discard(field_key)

    index += 1
    await state.update_data(
        answers=answers,
        skipped_fields=list(skipped_fields),
        index=index,
    )
    await _start_product_fields(message, state, lang)


# ------------------------------------------------------------------ ordering
def _valid_ethiopian_phone(value: str, kind: str) -> bool:
    return valid_ethiopian_phone(value, kind)


def _input_kind(key: str, field_type: str | None = None) -> str | None:
    phone_kind = phone_input_kind(key, field_type)
    if phone_kind:
        return phone_kind

    normalized_type = re.sub(r"[^a-z0-9]", "", (field_type or "").lower())
    if normalized_type == "bep20address":
        return "bep20_address"
    if normalized_type == "polygonaddress":
        return "polygon_address"

    normalized = re.sub(r"[^a-z0-9]", "", key.lower())
    aliases = {
        "phone_number": {
            "phone", "phonenumber", "mobile", "mobilenumber",
        },
        "recipient_phone": {
            "recipientphone", "recipientphonenumber",
        },
        "telegram_username": {
            "telegram", "telegramusername", "telegramuser", "username",
        },
        "safaricom_phone_number": {
            "safaricom", "safaricomphone", "safaricomphonenumber",
            "safaricomnumber",
        },
        "bep20_address": {
            "bep20", "bep20address", "bep20walletaddress",
            "bscaddress", "binancesmartchainaddress",
        },
        "polygon_address": {
            "polygon", "polygonaddress", "polygonwalletaddress",
            "maticaddress",
        },
    }
    return next(
        (kind for kind, names in aliases.items() if normalized in names),
        None,
    )


def _autofilled_product_keys(
    fields: list[dict],
    source_data: dict | None,
    *,
    source: str = "recipient",
) -> list[str]:
    available_kinds = {
        "phone_number" if kind == "recipient_phone" else kind
        for key, value in (source_data or {}).items()
        if value not in (None, "")
        if (kind := _input_kind(str(key))) is not None
    }
    result = []
    for field in fields:
        key = str(field.get("key", ""))
        kind = _input_kind(key, str(field.get("type", "")))
        if kind == "recipient_phone":
            kind = "phone_number"
        has_valid_carrier_phone = any(
            _input_kind(str(source_key)) == "phone_number"
            and _valid_ethiopian_phone(str(source_value), kind)
            for source_key, source_value in (source_data or {}).items()
            if source_value not in (None, "")
        ) if kind in {"ethio_telecom_phone_number", "safaricom_phone_number"} else False
        if kind in available_kinds or has_valid_carrier_phone:
            result.append(key)
    return result


def _autofill_product_answers(
    fields: list[dict],
    answers: dict,
    source_data: dict | None,
    *,
    source: str = "recipient",
) -> dict:
    values = {}
    for key, value in (source_data or {}).items():
        kind = _input_kind(str(key))
        if kind == "recipient_phone":
            kind = "phone_number"
        if kind and value not in (None, ""):
            values[kind] = str(value)

    result = dict(answers)
    for field in fields:
        key = str(field.get("key", ""))
        kind = _input_kind(key, str(field.get("type", "")))
        if kind == "recipient_phone":
            kind = "phone_number"
        source_kind = kind
        if (
            kind in {"ethio_telecom_phone_number", "safaricom_phone_number"}
            and kind not in values
        ):
            source_kind = "phone_number"
        if (
            kind
            and source_kind in values
            and key not in result
            and (
                kind not in {"ethio_telecom_phone_number", "safaricom_phone_number"}
                or _valid_ethiopian_phone(values[source_kind], kind)
            )
        ):
            result[key] = values[source_kind]
    return result


@router.callback_query(F.data.in_({"purchase:cart", "purchase:now"}))
async def confirm(
    call: CallbackQuery,
    state: FSMContext,
    store: Store,
    backend: Backend,
    settings: Settings,
    bot: Bot,
) -> None:
    lang = await _lang(store, call.from_user.id)
    data = await state.get_data()

    if not data.get("product_id"):
        await _send(call, t(lang, "session_expired"))
        return

    is_gift = bool(data.get("is_gift"))
    saved_recipient_id = data.get("saved_recipient_id") if is_gift else None
    recipient_data = (
        data.get("recipient_data")
        if is_gift and not saved_recipient_id
        else None
    )

    try:
        await _ensure_customer(backend, call.from_user)

        if call.data == "purchase:cart":
            await backend.add_cart_item(
                call.from_user.id,
                data["product_id"],
                1,
                data.get("answers", {}),
                is_gift=is_gift,
                recipient_data=recipient_data,
                saved_recipient_id=saved_recipient_id,
                face_value=data.get("face_value"),
                usdt_amount=data.get("usdt_amount"),
            )
            await state.clear()
            await _send(
                call,
                t(lang, "cart_item_added", name=esc(data["product_name"])),
                kb.cart_added_kb(lang),
            )
            return

        order = await backend.create_order(
            call.from_user.id,
            data["product_id"],
            data.get("answers", {}),
            is_gift=is_gift,
            recipient_data=recipient_data,
            saved_recipient_id=saved_recipient_id,
            reward_code=(
                None if data.get("pricing_mode") == "usdt"
                else data.get("buy_now_reward_code")
            ),
            face_value=data.get("face_value"),
            usdt_amount=data.get("usdt_amount"),
        )
    except BackendError as exc:
        if exc.code == "reward_unavailable":
            await state.update_data(
                buy_now_reward_code=None,
                buy_now_reward_preview=None,
            )
            await _show_confirm(call, state, lang)
            if isinstance(call.message, Message):
                await call.message.answer(
                    t(
                        lang,
                        "cart_reward_invalid",
                        message=t(lang, "reward_code_unavailable"),
                    ),
                    parse_mode="HTML",
                )
        elif exc.status == 409:
            await state.clear()
            await _send(call, t(lang, "stock_changed"), kb.back_menu_kb(lang))
        else:
            await _error(call, lang, exc)
        return

    await state.clear()
    await store.watch(order["order_number"], call.from_user.id, state_key(order["status"], None))

    methods = _order_methods(order)
    if not methods:
        await _send(call, t(lang, "no_methods"), kb.back_menu_kb(lang))
        return

    await _send(
        call,
        t(lang, "order_created", order=order["order_number"]),
        kb.methods_kb(lang, order["order_number"], methods),
    )


# ------------------------------------------------------------------ paying
async def _show_methods(call: CallbackQuery, lang: str, backend: Backend, order_number: str) -> None:
    try:
        order = await backend.order(order_number, call.from_user.id)
        accounts = await backend.receiving_accounts()
    except BackendError as exc:
        await _error(call, lang, exc)
        return

    order["payment_accounts"] = [
        account for account in accounts
        if account.get("method") != "wallet"
    ]
    methods = _order_methods(order)
    if not methods:
        await _send(call, t(lang, "no_methods"), kb.back_menu_kb(lang))
        return

    await _send(
        call,
        t(lang, "choose_method", order=esc(order_number)),
        kb.methods_kb(lang, order_number, methods),
    )


@router.callback_query(F.data.startswith("paymethods:"))
async def pay_methods(call: CallbackQuery, state: FSMContext, store: Store, backend: Backend) -> None:
    await state.clear()
    lang = await _lang(store, call.from_user.id)
    await _show_methods(call, lang, backend, call.data.split(":", 1)[1])


@router.callback_query(F.data.startswith("pay:"))
async def pay(
    call: CallbackQuery, state: FSMContext, store: Store, backend: Backend,
    bot: Bot, settings: Settings,
) -> None:
    lang = await _lang(store, call.from_user.id)
    try:
        _, order_number, method = call.data.split(":", 2)
        order = await backend.order(order_number, call.from_user.id)
        if order["status"] != "pending_payment":
            await _send(call, t(lang, "order_not_payable", status=status_label(lang, order["status"])))
            return

        if method == "wallet":
            result = await backend.pay_order_with_wallet(order_number, call.from_user.id)
        else:
            accounts = [a for a in await backend.receiving_accounts() if a["method"] == method]
            info = await backend.info()
    except (BackendError, ValueError) as exc:
        await _error(call, lang, exc)
        return

    if method == "wallet":
        await state.clear()
        await store.set_state(
            order_number,
            state_key(result["order_status"], result["payment"]["status"]),
        )
        await _send(call, t(lang, "proof_verified", order=order_number), kb.back_menu_kb(lang))
        return

    if not accounts:
        await _send(call, t(lang, "no_methods"), kb.back_menu_kb(lang))
        return

    text = instruction_text(
        lang,
        order_number=order_number,
        item=order_items_text(order),
        amount=order["total_amount"],
        method=method,
        accounts=accounts,
        cap=info["auto_verify_max_amount"],
        hold_minutes=_minutes_left(order.get("expires_at"), info["order_expiry_minutes"]),
    )
    await state.clear()
    await state.set_state(Flow.proof)
    await state.update_data(order_number=order_number, method=method)
    await _send(call, text, kb.pay_kb(lang, order_number))

async def _submit_claim(
    message: Message, state: FSMContext, store: Store, backend: Backend,
    lang: str, order_number: str, method: str, body: dict, bot: Bot, settings: Settings,
) -> None:
    try:
        result = await backend.submit_claim(order_number, body)
    except BackendError as exc:
        if exc.code == "reference_not_found":
            if method == "bank_transfer":  # CBE bank SMS has no number: identify by account + name
                await state.set_state(Flow.bank_account)
                await message.answer(t(lang, "bank_ask_account"))
            else:
                await message.answer(t(lang, "proof_not_found"))
            return
        if exc.status in (404, 409, 422) and exc.message:
            await message.answer(t(lang, "claim_conflict"))
            return
        await _error(message, lang, exc)
        return

    status = result["payment"]["status"]
    key = {"verified": "proof_verified", "needs_review": "proof_review"}.get(status, "proof_pending")
    await state.clear()
    # Record what the customer has just been told so the notifier does not repeat it.
    await store.set_state(order_number, state_key(result["order_status"], status))
    if status == "needs_review":
        await admin_notify.notify_review(bot, backend, store, settings, order_number)
    await message.answer(t(lang, key, order=order_number))


@router.message(Flow.proof, F.text)
async def got_proof(
    message: Message, state: FSMContext, store: Store, backend: Backend, bot: Bot, settings: Settings,
) -> None:
    lang = await _lang(store, message.from_user.id)
    data = await state.get_data()
    order_number, method = data["order_number"], data["method"]
    body = {"telegram_id": message.from_user.id, "method": method, "pasted_text": (message.text or "")[:2000]}
    await _submit_claim(message, state, store, backend, lang, order_number, method, body, bot, settings)


@router.message(Flow.proof)
async def proof_not_text(message: Message, store: Store) -> None:
    """A screenshot or file instead of text: ask for the text (we cannot read pictures)."""
    lang = await _lang(store, message.from_user.id)
    await message.answer(t(lang, "send_text"))


@router.message(Flow.bank_account, F.text)
async def got_bank_account(message: Message, state: FSMContext, store: Store) -> None:
    lang = await _lang(store, message.from_user.id)
    digits = re.sub(r"\D", "", message.text or "")
    if len(digits) < 4:
        await message.answer(t(lang, "bank_bad_account"))
        return
    await state.update_data(payer_account=digits[-4:])
    await state.set_state(Flow.bank_name)
    await message.answer(t(lang, "bank_ask_name"))


@router.message(Flow.bank_name, F.text)
async def got_bank_name(
    message: Message, state: FSMContext, store: Store, backend: Backend, bot: Bot, settings: Settings,
) -> None:
    lang = await _lang(store, message.from_user.id)
    name = (message.text or "").strip()
    if len(name) < 3 or len(name) > 150:
        await message.answer(t(lang, "field_invalid"))
        return
    data = await state.get_data()
    body = {
        "telegram_id": message.from_user.id,
        "method": "bank_transfer",
        "pasted_text": "bank transfer",  # no id available: the account digits and name identify it
        "payer_account": data["payer_account"],
        "payer_name": name,
    }
    await _submit_claim(message, state, store, backend, lang, data["order_number"], "bank_transfer", body, bot, settings)


# ------------------------------------------------------------------ my orders
async def show_orders(target: Message | CallbackQuery, lang: str, backend: Backend, user_id: int) -> None:
    try:
        orders = await backend.my_orders(user_id)
    except BackendError as exc:
        if exc.status == 404:  # never ordered, not registered yet
            orders = []
        else:
            await _error(target, lang, exc)
            return
    if not orders:
        await _send(target, t(lang, "orders_empty"), kb.back_menu_kb(lang))
        return
    await _send(target, t(lang, "orders_title"), kb.orders_kb(lang, orders))


@router.callback_query(F.data.startswith("order:"))
@router.callback_query(F.data.startswith("pendingorder:"))
async def open_order(call: CallbackQuery, store: Store, backend: Backend) -> None:
    lang = await _lang(store, call.from_user.id)
    pending_view = call.data.startswith("pendingorder:")
    number = call.data.split(":", 1)[1]
    try:
        order = await backend.order(number, call.from_user.id)
    except BackendError as exc:
        await _error(call, lang, exc)
        return
    text = _tidy(t(
        lang, "order_detail",
        order=esc(order["order_number"]), items=esc(order_items_text(order)),
        total=money(order["total_amount"]), status=order_status_label(lang, order["status"]),
        progress=progress_line(lang, order["status"]),
    ))
    await _send(call, text, kb.order_actions_kb(lang, order, pending_view=pending_view))


@router.callback_query(F.data.startswith("cancelorder:"))
async def cancel_order(call: CallbackQuery, state: FSMContext, store: Store, backend: Backend) -> None:
    await state.clear()
    lang = await _lang(store, call.from_user.id)
    number = call.data.split(":", 1)[1]
    try:
        await backend.cancel_order(number, call.from_user.id)
    except BackendError as exc:
        if exc.status == 409:
            await _send(call, t(lang, "order_cancel_conflict"))
            return
        await _error(call, lang, exc)
        return
    await store.forget(number)
    await _send(call, t(lang, "order_cancelled", order=esc(number)))


# ------------------------------------------------------------------ anything else (keep LAST)
@router.message(F.text)
async def fallback(message: Message, store: Store) -> None:
    lang = await _lang(store, message.from_user.id)
    await message.answer(t(lang, "menu_title"))
