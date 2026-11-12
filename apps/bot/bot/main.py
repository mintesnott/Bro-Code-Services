import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand

from bot.api import Backend
from bot.config import get_settings
from bot.handlers import router
from bot.notifier import notify_loop
from bot.store import Store

log = logging.getLogger("bot")

COMMANDS = {
    "en": [
        ("start", "Start / main menu"), ("shop", "Browse the shop"), ("orders", "My orders"),
        ("language", "Change language"), ("help", "Help"), ("cancel", "Cancel what I'm doing"),
    ],
    "am": [
        ("start", "ጀምር / ዋና ዝርዝር"), ("shop", "ሱቅ ይመልከቱ"), ("orders", "ትዕዛዞቼ"),
        ("language", "ቋንቋ ቀይር"), ("help", "እገዛ"), ("cancel", "የያዝኩትን ሰርዝ"),
    ],
}
DESCRIPTION = {
    "en": "Buy Telegram Premium, subscriptions and data bundles. Pay with Telebirr or CBE and get fast, automatic verification.",
    "am": "ቴሌግራም ፕሪሚየም፣ ደንበኝነቶችና የዳታ ፓኬጆችን ይግዙ። በቴሌብር ወይም በCBE ይክፈሉ — ፈጣን እና ራስ-ሰር ማረጋገጫ።",
}
SHORT_DESCRIPTION = {
    "en": "Premium subscriptions & data — fast and automatic.",
    "am": "ፕሪሚየም ደንበኝነቶችና ዳታ — ፈጣን እና ራስ-ሰር።",
}


async def configure_profile(bot: Bot) -> None:
    """Sets the bot's description and command menu in both languages. Failures never stop the bot."""
    try:
        await bot.set_my_commands([BotCommand(command=c, description=d) for c, d in COMMANDS["en"]])
        for lang in ("en", "am"):
            await bot.set_my_commands(
                [BotCommand(command=c, description=d) for c, d in COMMANDS[lang]], language_code=lang
            )
            await bot.set_my_description(DESCRIPTION[lang], language_code=lang)
            await bot.set_my_short_description(SHORT_DESCRIPTION[lang], language_code=lang)
        await bot.set_my_description(DESCRIPTION["en"])
        await bot.set_my_short_description(SHORT_DESCRIPTION["en"])
    except Exception as exc:
        log.warning("Could not update the bot profile: %s", type(exc).__name__)


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # its URLs can contain customer data

    settings = get_settings()
    bot = Bot(settings.TELEGRAM_BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    backend = Backend(settings.BACKEND_URL, settings.BOT_API_KEY)
    store = Store(settings.BOT_STATE_DB)

    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(router)
    # These are injected into handlers by parameter name.
    dp["backend"] = backend
    dp["store"] = store
    dp["settings"] = settings

    await configure_profile(bot)
    notifier = asyncio.create_task(notify_loop(bot, backend, store, settings.POLL_INTERVAL_SECONDS))
    try:
        await dp.start_polling(bot)
    finally:
        notifier.cancel()
        await backend.close()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
