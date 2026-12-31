import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramAPIError
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand, MenuButtonCommands, MenuButtonWebApp, WebAppInfo

from bot.admin_handlers import router as admin_router
from bot.api import Backend
from bot.catalogue_notify import catalogue_notify_loop
from bot.config import get_settings
from bot.handlers import router
from bot.notifier import notify_loop
from bot.store import Store
from bot.subscription import MembershipGateMiddleware

log = logging.getLogger("bot")

COMMANDS = {
    "en": [
        ("start", "Start the bot"),
        ("menu", "Open the main menu"),
        ("shop", "Browse products"),
        ("cart", "View your cart"),
        ("orders", "View your orders"),
        ("wallet", "Wallet (coming soon)"),
        ("profile", "View your profile"),
        ("help", "Help and support"),
        ("language", "Change language"),
        ("policies", "View policies"),
        ("campaigns", "Campaigns and referrals"),
        ("cancel", "Cancel current action"),
    ],
    "am": [
        ("start", "ቦቱን ጀምር"),
        ("menu", "ዋና ምናሌ"),
        ("shop", "ምርቶችን ይመልከቱ"),
        ("cart", "የግዢ ጋሪዎን ይመልከቱ"),
        ("orders", "ትዕዛዞቼን ይመልከቱ"),
        ("wallet", "ዋሌት (በቅርቡ)"),
        ("profile", "መገለጫዬ"),
        ("help", "እገዛ እና ድጋፍ"),
        ("language", "ቋንቋ ይቀይሩ"),
        ("policies", "ፖሊሲዎችን ይመልከቱ"),
        ("campaigns", "ዘመቻዎች እና ሪፈራሎች"),
        ("cancel", "አሁን ያለውን ተግባር ይሰርዙ"),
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


async def configure_profile(bot: Bot, miniapp_url: str = "") -> None:
    """Sets the bot's description and command menu in both languages. Failures never stop the bot."""
    try:
        menu_button = (
            MenuButtonWebApp(
                text="Open Store",
                web_app=WebAppInfo(url=miniapp_url.strip()),
            )
            if miniapp_url.strip()
            else MenuButtonCommands()
        )
        await bot.set_chat_menu_button(menu_button=menu_button)
        await bot.set_my_commands([BotCommand(command=c, description=d) for c, d in COMMANDS["en"]])
        for lang in ("en", "am"):
            await bot.set_my_commands(
                [BotCommand(command=c, description=d) for c, d in COMMANDS[lang]], language_code=lang
            )
            await bot.set_my_description(DESCRIPTION[lang], language_code=lang)
            await bot.set_my_short_description(SHORT_DESCRIPTION[lang], language_code=lang)
        await bot.set_my_description(DESCRIPTION["en"])
        await bot.set_my_short_description(SHORT_DESCRIPTION["en"])
    except TelegramAPIError as exc:
        log.warning("Could not update the bot profile: %s", type(exc).__name__)


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # its URLs can contain customer data

    settings = get_settings()
    bot = Bot(settings.TELEGRAM_BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    backend = Backend(settings.BACKEND_URL, settings.BOT_API_KEY)
    store = Store(settings.BOT_STATE_DB)

    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(admin_router)   # admin commands first
    router.message.outer_middleware(MembershipGateMiddleware())
    router.callback_query.outer_middleware(MembershipGateMiddleware())
    dp.include_router(router)
    # These are injected into handlers by parameter name.
    dp["backend"] = backend
    dp["store"] = store
    dp["settings"] = settings

    await configure_profile(bot, settings.MINIAPP_URL)
    notifier = asyncio.create_task(notify_loop(bot, backend, store, settings, settings.POLL_INTERVAL_SECONDS))
    catalogue_notifier = asyncio.create_task(
        catalogue_notify_loop(bot, backend, store)
    )
    try:
        await dp.start_polling(bot)
    finally:
        notifier.cancel()
        catalogue_notifier.cancel()
        await asyncio.gather(
            notifier,
            catalogue_notifier,
            return_exceptions=True,
        )
        await backend.close()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
