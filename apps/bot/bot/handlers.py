from __future__ import annotations

import logging
import math
import re
from datetime import datetime, timezone
from pathlib import Path

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, FSInputFile, Message, User

from bot import keyboards as kb
from bot.api import Backend, BackendError
from bot.config import Settings
from bot.events import state_key
from bot.store import Store
from bot.texts import (
    MENU_LABELS, category_icon, esc, instruction_text, money, order_items_text, progress_line, status_label, t,
)

log = logging.getLogger("bot")
router = Router()


class Flow(StatesGroup):
    field = State()          # collecting the details a product needs (phone number, username...)
    proof = State()          # waiting for the customer's SMS / transaction number
    bank_account = State()   # CBE bank transfer without a number: last 4 digits
    bank_name = State()      # CBE bank transfer without a number: name on the account


# ------------------------------------------------------------------ helpers
async def _lang(store: Store, user_id: int) -> str:
    return await store.get_lang(user_id) or "en"


async def _send(target: Message | CallbackQuery, text: str, markup=None) -> None:
    """Edit the current message for button presses; send a new one after typed messages."""
    if isinstance(target, CallbackQuery):
        message = target.message
        if isinstance(message, Message):
            try:
                await message.edit_text(text, reply_markup=markup)
            except TelegramBadRequest as exc:
                if "not modified" not in str(exc):
                    await message.answer(text, reply_markup=markup)
        await target.answer()
    else:
        await target.answer(text, reply_markup=markup)


async def _error(target: Message | CallbackQuery, lang: str, exc: Exception) -> None:
    unreachable = isinstance(exc, BackendError) and exc.status == 0
    if not unreachable:
        status = getattr(exc, "status", "?")
        log.warning("Backend call failed (status %s)", status)
    await _send(target, t(lang, "error_unreachable" if unreachable else "error_generic"), kb.menu_kb(lang))


async def _ensure_customer(backend: Backend, user: User) -> None:
    await backend.upsert_customer(user.id, user.full_name or str(user.id), user.username)


def _methods(accounts: list[dict]) -> list[str]:
    seen: list[str] = []
    for account in accounts:
        if account["method"] not in seen:
            seen.append(account["method"])
    return seen


def _minutes_left(expires_at: str | None, fallback: int) -> int:
    try:
        expires = datetime.fromisoformat(expires_at)  # type: ignore[arg-type]
        seconds = (expires - datetime.now(timezone.utc)).total_seconds()
        return max(1, math.ceil(seconds / 60))
    except (TypeError, ValueError):
        return fallback


async def _home(target: Message | CallbackQuery, lang: str) -> None:
    await _send(target, t(lang, "menu_title"), kb.menu_kb(lang))


def _tidy(text: str) -> str:
    """Collapse the blank lines left behind by empty fields."""
    return re.sub(r"\n{3,}", "\n\n", text).strip()


BANNER = Path(__file__).resolve().parent.parent / "assets" / "banner.jpg"


async def _welcome(message: Message, lang: str) -> None:
    """Welcome card (with the banner image if you added one) + the permanent button bar + the menu."""
    caption = t(lang, "welcome")
    keyboard = kb.main_reply_kb(lang)
    if BANNER.exists():
        await message.answer_photo(FSInputFile(BANNER), caption=caption, reply_markup=keyboard)
    else:
        await message.answer(caption, reply_markup=keyboard)
    await message.answer(t(lang, "menu_title"), reply_markup=kb.menu_kb(lang))


# ------------------------------------------------------------------ start, language, menu
@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext, store: Store) -> None:
    await state.clear()
    lang = await store.get_lang(message.from_user.id)
    if lang is None:
        await message.answer(t("en", "choose_language"), reply_markup=kb.language_kb())
        return
    await _welcome(message, lang)


@router.callback_query(F.data.startswith("lang:"))
async def choose_language(call: CallbackQuery, store: Store, backend: Backend) -> None:
    lang = call.data.split(":", 1)[1]
    if lang not in ("en", "am"):
        await call.answer()
        return
    await store.set_lang(call.from_user.id, lang)
    try:
        await _ensure_customer(backend, call.from_user)
    except BackendError as exc:
        await _error(call, lang, exc)
        return
    await _send(call, t(lang, "lang_set"))
    if isinstance(call.message, Message):
        await _welcome(call.message, lang)


@router.message(Command("menu"))
async def cmd_menu(message: Message, state: FSMContext, store: Store) -> None:
    await state.clear()
    await _home(message, await _lang(store, message.from_user.id))


@router.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext, store: Store) -> None:
    await state.clear()
    lang = await _lang(store, message.from_user.id)
    await message.answer(t(lang, "flow_cancelled"), reply_markup=kb.menu_kb(lang))


@router.message(Command("language"))
async def cmd_language(message: Message) -> None:
    await message.answer(t("en", "choose_language"), reply_markup=kb.language_kb())


@router.message(Command("shop"))
async def cmd_shop(message: Message, state: FSMContext, store: Store, backend: Backend) -> None:
    await state.clear()
    await show_shop(message, await _lang(store, message.from_user.id), backend)


@router.message(Command("orders"))
async def cmd_orders(message: Message, state: FSMContext, store: Store, backend: Backend) -> None:
    await state.clear()
    await show_orders(message, await _lang(store, message.from_user.id), backend, message.from_user.id)


@router.message(Command("help"))
async def cmd_help(message: Message, store: Store, settings: Settings) -> None:
    await show_help(message, await _lang(store, message.from_user.id), settings)


@router.message(F.text.in_(MENU_LABELS["shop"]))
async def btn_shop(message: Message, state: FSMContext, store: Store, backend: Backend) -> None:
    await state.clear()
    await show_shop(message, await _lang(store, message.from_user.id), backend)


@router.message(F.text.in_(MENU_LABELS["orders"]))
async def btn_orders(message: Message, state: FSMContext, store: Store, backend: Backend) -> None:
    await state.clear()
    await show_orders(message, await _lang(store, message.from_user.id), backend, message.from_user.id)


@router.message(F.text.in_(MENU_LABELS["language"]))
async def btn_language(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(t("en", "choose_language"), reply_markup=kb.language_kb())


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
    elif target == "orders":
        await show_orders(call, lang, backend, call.from_user.id)
    elif target == "language":
        await _send(call, t("en", "choose_language"), kb.language_kb())
    elif target == "help":
        await show_help(call, lang, settings)
    else:
        await call.answer()


@router.callback_query(F.data == "flow:cancel")
async def flow_cancel(call: CallbackQuery, state: FSMContext, store: Store) -> None:
    await state.clear()
    lang = await _lang(store, call.from_user.id)
    await _send(call, t(lang, "flow_cancelled"), kb.menu_kb(lang))


async def show_help(target: Message | CallbackQuery, lang: str, settings: Settings) -> None:
    contact = settings.SUPPORT_CONTACT.strip()
    support = t(lang, "support_line", contact=esc(contact)) if contact else t(lang, "support_none")
    await _send(target, t(lang, "help", support=support), kb.back_menu_kb(lang))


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


@router.callback_query(F.data.startswith("cat:"))
async def open_category(call: CallbackQuery, store: Store, backend: Backend) -> None:
    lang = await _lang(store, call.from_user.id)
    try:
        detail = await backend.category(call.data[4:])
    except BackendError as exc:
        await _error(call, lang, exc)
        return
    text = _tidy(t(
        lang, "category_title",
        icon=category_icon(detail["name"], "📁"), name=esc(detail["name"]), description=esc(detail.get("description")),
    ))
    if detail["children"] or detail["products"]:
        text += "\n\n" + t(lang, "pick_option")
    else:
        text += "\n\n" + t(lang, "category_empty")
    await _send(call, text, kb.category_kb(lang, detail))


@router.callback_query(F.data.startswith("prod:"))
async def open_product(call: CallbackQuery, store: Store, backend: Backend) -> None:
    lang = await _lang(store, call.from_user.id)
    try:
        product = await backend.product(call.data[5:])
    except BackendError as exc:
        await _error(call, lang, exc)
        return
    text = _tidy(t(
        lang, "product_card",
        icon=category_icon(product["name"], "📦"), name=esc(product["name"]),
        description=esc(product.get("description")), price=money(product["price"]),
    ))
    await _send(call, text, kb.product_kb(lang, product))


# ------------------------------------------------------------------ ordering
async def _ask_field(target: Message | CallbackQuery, lang: str, field: dict) -> None:
    key = "ask_field" if field.get("required", True) else "ask_field_optional"
    await _send(target, t(lang, key, label=esc(field.get("label") or field["key"])))


async def _show_confirm(target: Message | CallbackQuery, state: FSMContext, lang: str) -> None:
    data = await state.get_data()
    details = "".join(
        f"\n📝 {esc(f.get('label') or f['key'])}: {esc(data['answers'][f['key']])}"
        for f in data["fields"]
        if f["key"] in data["answers"]
    )
    text = t(
        lang, "confirm_order",
        icon=category_icon(data["product_name"], "📦"), name=esc(data["product_name"]),
        price=money(data["price"]), details=details,
    )
    await _send(target, text, kb.confirm_kb(lang))


@router.callback_query(F.data.startswith("buy:"))
async def buy(call: CallbackQuery, state: FSMContext, store: Store, backend: Backend) -> None:
    lang = await _lang(store, call.from_user.id)
    try:
        product = await backend.product(call.data[4:])
    except BackendError as exc:
        await _error(call, lang, exc)
        return
    fields = product.get("input_fields") or []
    await state.clear()
    await state.update_data(
        product_id=product["id"], product_name=product["name"], price=str(product["price"]),
        fields=fields, answers={}, index=0,
    )
    if fields:
        await state.set_state(Flow.field)
        await _ask_field(call, lang, fields[0])
    else:
        await _show_confirm(call, state, lang)


@router.message(Flow.field, F.text)
async def got_field(message: Message, state: FSMContext, store: Store) -> None:
    lang = await _lang(store, message.from_user.id)
    data = await state.get_data()
    fields, index = data["fields"], data["index"]
    field = fields[index]
    value = (message.text or "").strip()

    answers = dict(data["answers"])
    if value == "-" and not field.get("required", True):
        pass  # skipped optional field
    elif not value or len(value) > 100:
        await message.answer(t(lang, "field_invalid"))
        return
    else:
        answers[field["key"]] = value

    index += 1
    await state.update_data(answers=answers, index=index)
    if index < len(fields):
        await _ask_field(message, lang, fields[index])
    else:
        await state.set_state(None)
        await _show_confirm(message, state, lang)


@router.callback_query(F.data == "confirm")
async def confirm(call: CallbackQuery, state: FSMContext, store: Store, backend: Backend) -> None:
    lang = await _lang(store, call.from_user.id)
    data = await state.get_data()
    if not data.get("product_id"):
        await _send(call, t(lang, "session_expired"), kb.menu_kb(lang))
        return
    try:
        await _ensure_customer(backend, call.from_user)
        order = await backend.create_order(call.from_user.id, data["product_id"], data.get("answers", {}))
    except BackendError as exc:
        await _error(call, lang, exc)
        return
    await state.clear()
    await store.watch(order["order_number"], call.from_user.id, state_key(order["status"], None))

    methods = _methods(order["payment_accounts"])
    if not methods:
        await _send(call, t(lang, "no_methods"), kb.back_menu_kb(lang))
        return
    await _send(call, t(lang, "order_created", order=order["order_number"]), kb.methods_kb(lang, order["order_number"], methods))


# ------------------------------------------------------------------ paying
async def _show_methods(call: CallbackQuery, lang: str, backend: Backend, order_number: str) -> None:
    try:
        accounts = await backend.receiving_accounts()
    except BackendError as exc:
        await _error(call, lang, exc)
        return
    methods = _methods(accounts)
    if not methods:
        await _send(call, t(lang, "no_methods"), kb.back_menu_kb(lang))
        return
    await _send(call, t(lang, "choose_method", order=esc(order_number)), kb.methods_kb(lang, order_number, methods))


@router.callback_query(F.data.startswith("paymethods:"))
async def pay_methods(call: CallbackQuery, state: FSMContext, store: Store, backend: Backend) -> None:
    await state.clear()
    lang = await _lang(store, call.from_user.id)
    await _show_methods(call, lang, backend, call.data.split(":", 1)[1])


@router.callback_query(F.data.startswith("pay:"))
async def pay(call: CallbackQuery, state: FSMContext, store: Store, backend: Backend) -> None:
    lang = await _lang(store, call.from_user.id)
    try:
        _, order_number, method = call.data.split(":", 2)
        order = await backend.order(order_number, call.from_user.id)
        if order["status"] != "pending_payment":
            await _send(call, t(lang, "order_not_payable", status=status_label(lang, order["status"])), kb.menu_kb(lang))
            return
        accounts = [a for a in await backend.receiving_accounts() if a["method"] == method]
        info = await backend.info()
    except (BackendError, ValueError) as exc:
        await _error(call, lang, exc)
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
    lang: str, order_number: str, method: str, body: dict,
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
            await message.answer(t(lang, "claim_conflict", detail=esc(exc.message)), reply_markup=kb.menu_kb(lang))
            return
        await _error(message, lang, exc)
        return

    status = result["payment"]["status"]
    key = {"verified": "proof_verified", "needs_review": "proof_review"}.get(status, "proof_pending")
    await state.clear()
    # Record what the customer has just been told so the notifier does not repeat it.
    await store.set_state(order_number, state_key(result["order_status"], status))
    await message.answer(t(lang, key, order=order_number), reply_markup=kb.menu_kb(lang))


@router.message(Flow.proof, F.text)
async def got_proof(message: Message, state: FSMContext, store: Store, backend: Backend) -> None:
    lang = await _lang(store, message.from_user.id)
    data = await state.get_data()
    order_number, method = data["order_number"], data["method"]
    body = {"telegram_id": message.from_user.id, "method": method, "pasted_text": (message.text or "")[:2000]}
    await _submit_claim(message, state, store, backend, lang, order_number, method, body)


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
async def got_bank_name(message: Message, state: FSMContext, store: Store, backend: Backend) -> None:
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
    await _submit_claim(message, state, store, backend, lang, data["order_number"], "bank_transfer", body)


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
async def open_order(call: CallbackQuery, store: Store, backend: Backend) -> None:
    lang = await _lang(store, call.from_user.id)
    number = call.data.split(":", 1)[1]
    try:
        order = await backend.order(number, call.from_user.id)
    except BackendError as exc:
        await _error(call, lang, exc)
        return
    text = _tidy(t(
        lang, "order_detail",
        order=esc(order["order_number"]), items=esc(order_items_text(order)),
        total=money(order["total_amount"]), status=status_label(lang, order["status"]),
        progress=progress_line(lang, order["status"]),
    ))
    await _send(call, text, kb.order_actions_kb(lang, order))


@router.callback_query(F.data.startswith("cancelorder:"))
async def cancel_order(call: CallbackQuery, state: FSMContext, store: Store, backend: Backend) -> None:
    await state.clear()
    lang = await _lang(store, call.from_user.id)
    number = call.data.split(":", 1)[1]
    try:
        await backend.cancel_order(number, call.from_user.id)
    except BackendError as exc:
        if exc.status == 409:
            await _send(call, t(lang, "claim_conflict", detail=esc(exc.message)), kb.menu_kb(lang))
            return
        await _error(call, lang, exc)
        return
    await store.forget(number)
    await _send(call, t(lang, "order_cancelled", order=esc(number)), kb.menu_kb(lang))


# ------------------------------------------------------------------ anything else (keep LAST)
@router.message(F.text)
async def fallback(message: Message, store: Store) -> None:
    lang = await _lang(store, message.from_user.id)
    await message.answer(t(lang, "menu_title"), reply_markup=kb.menu_kb(lang))
