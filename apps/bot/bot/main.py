import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage

from bot.api import Backend
from bot.config import get_settings
from bot.handlers import router
from bot.notifier import notify_loop
from bot.store import Store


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

    notifier = asyncio.create_task(notify_loop(bot, backend, store, settings.POLL_INTERVAL_SECONDS))
    try:
        await dp.start_polling(bot)
    finally:
        notifier.cancel()
        await backend.close()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
