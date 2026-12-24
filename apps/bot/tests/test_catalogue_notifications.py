import asyncio

from aiogram.exceptions import TelegramForbiddenError
from aiogram.methods import SendPhoto

from bot import catalogue_notify


class FakeBackend:
    def __init__(self, recipients):
        self.recipients = recipients
        self.recipient_requests = 0

    async def notification_recipients(self):
        self.recipient_requests += 1
        return self.recipients


class FakeStore:
    def __init__(self, languages):
        self.languages = languages
        self.language_requests = []

    async def get_lang(self, chat_id):
        self.language_requests.append(chat_id)
        return self.languages.get(chat_id)


class FakeBot:
    def __init__(self, failing_chat_ids=None):
        self.sent_photos = []
        self.failing_chat_ids = set(failing_chat_ids or [])

    async def send_photo(self, **kwargs):
        chat_id = kwargs["chat_id"]
        if chat_id in self.failing_chat_ids:
            raise TelegramForbiddenError(
                method=SendPhoto(chat_id=chat_id, photo="test"),
                message="Forbidden: bot was blocked by the user",
            )
        self.sent_photos.append(kwargs)


def test_broadcast_sends_all_pages_and_reuses_rendered_images_per_language(
    monkeypatch,
):
    async def scenario():
        async def available_groups(backend):
            return ["available-products"]

        monkeypatch.setattr(
            catalogue_notify, "_available_product_groups", available_groups
        )

        render_calls = []

        def fake_render(groups, lang):
            render_calls.append((groups, lang))
            return [f"{lang}-page-1".encode(), f"{lang}-page-2".encode()]

        monkeypatch.setattr(
            catalogue_notify, "render_catalog_images", fake_render
        )

        backend = FakeBackend([101, 102, 103])
        store = FakeStore({101: "en", 102: "en", 103: "am"})
        bot = FakeBot()

        await catalogue_notify.run_once(bot, backend, store)

        assert backend.recipient_requests == 1
        assert store.language_requests == [101, 102, 103]
        assert render_calls == [
            (["available-products"], "en"),
            (["available-products"], "am"),
        ]
        assert [
            (item["chat_id"], item["photo"].filename)
            for item in bot.sent_photos
        ] == [
            (101, "available-products-1.png"),
            (101, "available-products-2.png"),
            (102, "available-products-1.png"),
            (102, "available-products-2.png"),
            (103, "available-products-1.png"),
            (103, "available-products-2.png"),
        ]

    asyncio.run(scenario())


def test_broadcast_defaults_to_english_without_saved_language(monkeypatch):
    async def scenario():
        async def available_groups(backend):
            return ["available-products"]

        monkeypatch.setattr(
            catalogue_notify, "_available_product_groups", available_groups
        )

        render_calls = []
        monkeypatch.setattr(
            catalogue_notify,
            "render_catalog_images",
            lambda groups, lang: render_calls.append(lang) or [b"english-page"],
        )

        bot = FakeBot()
        await catalogue_notify.run_once(
            bot, FakeBackend([101]), FakeStore({})
        )

        assert render_calls == ["en"]
        assert len(bot.sent_photos) == 1
        assert bot.sent_photos[0]["chat_id"] == 101

    asyncio.run(scenario())


def test_blocked_customer_does_not_stop_broadcast_to_later_customers(
    monkeypatch,
):
    async def scenario():
        async def available_groups(backend):
            return ["available-products"]

        monkeypatch.setattr(
            catalogue_notify, "_available_product_groups", available_groups
        )
        monkeypatch.setattr(
            catalogue_notify,
            "render_catalog_images",
            lambda groups, lang: [b"catalogue-page"],
        )

        bot = FakeBot(failing_chat_ids={101})
        await catalogue_notify.run_once(
            bot,
            FakeBackend([101, 102]),
            FakeStore({101: "en", 102: "en"}),
        )

        assert [item["chat_id"] for item in bot.sent_photos] == [102]

    asyncio.run(scenario())


def test_empty_catalogue_skips_recipient_lookup_and_sending(monkeypatch):
    async def scenario():
        async def available_groups(backend):
            return []

        monkeypatch.setattr(
            catalogue_notify, "_available_product_groups", available_groups
        )

        backend = FakeBackend([101])
        bot = FakeBot()

        await catalogue_notify.run_once(bot, backend, FakeStore({}))

        assert backend.recipient_requests == 0
        assert bot.sent_photos == []

    asyncio.run(scenario())