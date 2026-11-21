"""Admin-only commands and buttons: see what to deliver, mark it in progress / delivered."""
from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from bot import keyboards as kb
from bot.admin_text import parse_ids, render_admin_card
from bot.api import Backend, BackendError
from bot.config import Settings

router = Router()
_ACTIONS = {"proc": "processing", "done": "completed"}


def _is_admin(settings: Settings, user_id: int) -> bool:
    return user_id in parse_ids(settings.ADMIN_IDS)


@router.message(Command("link"))
async def cmd_link(
    message: Message,
    command: CommandObject,
    backend: Backend,
    settings: Settings,
) -> None:
    if message.chat.type != "private":
        await message.answer("Please use this command in a private chat with the bot.")
        return

    if message.from_user is None or not _is_admin(settings, message.from_user.id):
        return

    code = (command.args or "").strip()
    if len(code) != 16 or any(char.upper() not in "0123456789ABCDEF" for char in code):
        await message.answer("Usage: /link YOUR_16_CHARACTER_CODE")
        return

    try:
        await backend.admin_link(code, message.from_user.id)
    except BackendError:
        await message.answer("Account linking failed. Generate a new code from the dashboard and try again.")
        return

    await message.answer("✅ Your Telegram account is now linked to your dashboard account.")


@router.message(Command("todo"))
@router.message(Command("admin"))
async def cmd_todo(message: Message, backend: Backend, settings: Settings) -> None:
    if not _is_admin(settings, message.from_user.id):
        return  # silently ignore: customers should not learn that this command exists
    try:
        orders = await backend.admin_todo(message.from_user.id)
    except BackendError:
        await message.answer("⚠️ Could not load orders. Is the backend running?")
        return
    if not orders:
        await message.answer("🎉 Nothing to deliver right now.")
        return
    for detail in orders:
        await message.answer(
            render_admin_card(detail),
            reply_markup=kb.admin_kb(detail["order_number"], detail["status"], detail["customer"].get("telegram_id")),
        )


@router.callback_query(F.data.startswith("adm:"))
async def admin_action(call: CallbackQuery, backend: Backend, settings: Settings) -> None:
    if not _is_admin(settings, call.from_user.id):
        await call.answer("Not allowed", show_alert=True)
        return
    try:
        _, action, number = call.data.split(":", 2)
        target = _ACTIONS[action]
        await backend.admin_set_status(number, target, call.from_user.id)
        detail = await backend.admin_order(number, call.from_user.id)
    except (BackendError, KeyError, ValueError) as exc:
        await call.answer((getattr(exc, "message", None) or "Could not update")[:150], show_alert=True)
        return
    if isinstance(call.message, Message):
        markup = kb.admin_kb(number, detail["status"], detail["customer"].get("telegram_id"))
        await call.message.edit_text(render_admin_card(detail), reply_markup=markup)
    await call.answer("Updated ✅")   # the customer is told automatically by the notifier


def _extract_entity_text(text: str, offset: int, length: int) -> str:
    """Extract a Telegram entity using Telegram's UTF-16 offsets."""
    encoded = text.encode("utf-16-le")
    start = offset * 2
    end = (offset + length) * 2
    return encoded[start:end].decode("utf-16-le")


class EmojiCapture(StatesGroup):
    waiting = State()


@router.message(Command("emoji_ids"))
async def cmd_emoji_ids(
    message: Message,
    state: FSMContext,
    settings: Settings,
) -> None:
    if (
        message.chat.type != "private"
        or message.from_user is None
        or not _is_admin(settings, message.from_user.id)
    ):
        return

    await state.set_state(EmojiCapture.waiting)
    await message.answer(
        "Send one message containing your selected Telegram Premium "
        "custom emojis. You can send several together."
    )


@router.message(EmojiCapture.waiting)
async def capture_custom_emoji_ids(
    message: Message,
    state: FSMContext,
    settings: Settings,
) -> None:
    if (
        message.chat.type != "private"
        or message.from_user is None
        or not _is_admin(settings, message.from_user.id)
    ):
        await state.clear()
        return

    text = message.text or message.caption or ""
    entities = message.entities or message.caption_entities or []
    found = []

    for entity in entities:
        if entity.type != "custom_emoji" or not entity.custom_emoji_id:
            continue

        alt = _extract_entity_text(text, entity.offset, entity.length)
        entry = (alt, entity.custom_emoji_id)

        if entry not in found:
            found.append(entry)

    await state.clear()

    if not found:
        await message.answer(
            "No custom emoji entities were detected. "
            "Please send actual Telegram custom emojis, not ordinary Unicode emojis, "
            "and run /emoji_ids again."
        )
        return

    lines = [
        f"{alt} — <code>{emoji_id}</code>"
        for alt, emoji_id in found
    ]
	
    await message.answer(
        "<b>Detected Telegram custom emoji IDs</b>\n\n"
        + "\n".join(lines)
        + f"\n\nTotal: {len(found)}"
    )
