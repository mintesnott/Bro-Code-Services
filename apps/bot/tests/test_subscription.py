import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from aiogram.types import Message, User

from bot.subscription import (
    MembershipGateMiddleware,
    _channel_chat_id,
    _is_member,
    check_memberships,
    membership_is_current,
)


@pytest.mark.parametrize(
    ("status", "is_member", "expected"),
    [
        ("member", False, True),
        ("administrator", False, True),
        ("creator", False, True),
        ("restricted", True, True),
        ("restricted", False, False),
        ("left", False, False),
        ("kicked", False, False),
    ],
)
def test_membership_status_interpretation(status, is_member, expected):
    member = SimpleNamespace(status=status, is_member=is_member)
    assert _is_member(member) is expected


@pytest.mark.parametrize(
    ("link", "expected"),
    [
        ("https://t.me/discountedtele", "@discountedtele"),
        ("https://t.me/brocodeservicee", "@brocodeservicee"),
        ("http://www.t.me/example_channel", "@example_channel"),
    ],
)
def test_public_channel_link_to_chat_id(link, expected):
    assert _channel_chat_id(link) == expected


@pytest.mark.parametrize(
    "link",
    [
        "",
        "https://example.com/channel",
        "https://t.me/+privateinvite",
        "https://t.me/joinchat/invite",
        "https://t.me/channel/extra",
        "https://t.me/channel?start=payload",
        "https://t.me/channel#section",
    ],
)
def test_invalid_channel_links_are_rejected(link):
    with pytest.raises(ValueError):
        _channel_chat_id(link)


def test_check_memberships_checks_all_three_destinations():
    async def run():
        bot = SimpleNamespace(
            get_chat_member=AsyncMock(
                side_effect=[
                    SimpleNamespace(status="member", is_member=True),
                    SimpleNamespace(status="administrator", is_member=True),
                    SimpleNamespace(status="member", is_member=True),
                ]
            )
        )
        settings = SimpleNamespace(
            CHANNEL1="https://t.me/discountedtele",
            CHANNEL2="https://t.me/brocodeservicee",
            LOGS_URL="https://t.me/brocodeactivity",
        )

        results, check_failed = await check_memberships(bot, settings, 123)

        assert results == (True, True, True)
        assert check_failed is False
        assert bot.get_chat_member.await_count == 3
        bot.get_chat_member.assert_any_await(
            chat_id="@discountedtele", user_id=123
        )
        bot.get_chat_member.assert_any_await(
            chat_id="@brocodeservicee", user_id=123
        )
        bot.get_chat_member.assert_any_await(
            chat_id="@brocodeactivity", user_id=123
        )
    asyncio.run(run())

def test_check_memberships_denies_when_user_has_not_joined():
    async def run():
        bot = SimpleNamespace(
            get_chat_member=AsyncMock(
                side_effect=[
                    SimpleNamespace(status="member", is_member=True),
                    SimpleNamespace(status="left", is_member=False),
                    SimpleNamespace(status="member", is_member=True),
                ]
            )
        )
        settings = SimpleNamespace(
            CHANNEL1="https://t.me/discountedtele",
            CHANNEL2="https://t.me/brocodeservicee",
            LOGS_URL="https://t.me/brocodeactivity",
        )

        results, check_failed = await check_memberships(bot, settings, 123)

        assert results == (True, False, True)
        assert check_failed is False
    asyncio.run(run())

def test_check_memberships_fails_closed_on_api_error():
    async def run():
        bot = SimpleNamespace(
            get_chat_member=AsyncMock(
                side_effect=[
                    SimpleNamespace(status="member", is_member=True),
                    RuntimeError("Telegram API unavailable"),
                    SimpleNamespace(status="member", is_member=True),
                ]
            )
        )
        settings = SimpleNamespace(
            CHANNEL1="https://t.me/discountedtele",
            CHANNEL2="https://t.me/brocodeservicee",
            LOGS_URL="https://t.me/brocodeactivity",
        )

        results, check_failed = await check_memberships(bot, settings, 123)

        assert results == (True, False, True)
        assert check_failed is True
    asyncio.run(run())

def test_check_memberships_fails_closed_when_channel_missing():
    async def run():
        bot = SimpleNamespace(get_chat_member=AsyncMock())
        settings = SimpleNamespace(
            CHANNEL1="https://t.me/discountedtele",
            CHANNEL2="https://t.me/brocodeservicee",
            LOGS_URL="",
        )

        results, check_failed = await check_memberships(bot, settings, 123)

        assert results == (False, False, False)
        assert check_failed is True
        bot.get_chat_member.assert_not_awaited()
    asyncio.run(run())

def test_membership_cache_avoids_rechecking_recent_verification():
    async def run():
        bot = SimpleNamespace(get_chat_member=AsyncMock())
        settings = SimpleNamespace(CHANNEL1="", CHANNEL2="", LOGS_URL="")
        store = SimpleNamespace(
            membership_verified_at=AsyncMock(return_value=1000.0),
            mark_membership_verified=AsyncMock(),
            clear_membership_verified=AsyncMock(),
        )

        # Patch time so the cached verification is still within its TTL.
        from bot import subscription

        original_time = subscription.time.time
        subscription.time.time = lambda: 1001.0
        try:
            allowed, check_failed, results = await membership_is_current(
                bot, settings, store, 123
            )
        finally:
            subscription.time.time = original_time

        assert allowed is True
        assert check_failed is False
        assert results == (True, True, True)
        bot.get_chat_member.assert_not_awaited()
    asyncio.run(run())



def _middleware_message(user_id: int, text: str = "Shop") -> Message:
    user = User.model_construct(id=user_id, is_bot=False, first_name="Test")
    return Message.model_construct(
        message_id=1,
        date=None,
        chat=None,
        from_user=user,
        text=text,
    )


def test_membership_middleware_allows_admin_without_checking_membership():
    async def run():
        event = _middleware_message(123)
        handler = AsyncMock(return_value="handled")
        bot = SimpleNamespace(get_chat_member=AsyncMock())
        store = SimpleNamespace(get_lang=AsyncMock())
        middleware = MembershipGateMiddleware()

        result = await middleware(
            handler,
            event,
            {
                "settings": SimpleNamespace(ADMIN_IDS="123"),
                "store": store,
                "bot": bot,
            },
        )

        assert result == "handled"
        handler.assert_awaited_once()
        store.get_lang.assert_not_awaited()
        bot.get_chat_member.assert_not_awaited()

    asyncio.run(run())


def test_membership_middleware_allows_start_to_reach_its_handler():
    async def run():
        event = _middleware_message(123, "/start")
        handler = AsyncMock(return_value="started")
        bot = SimpleNamespace(get_chat_member=AsyncMock())
        store = SimpleNamespace(get_lang=AsyncMock())
        middleware = MembershipGateMiddleware()

        result = await middleware(
            handler,
            event,
            {
                "settings": SimpleNamespace(ADMIN_IDS=""),
                "store": store,
                "bot": bot,
            },
        )

        assert result == "started"
        handler.assert_awaited_once()
        store.get_lang.assert_not_awaited()
        bot.get_chat_member.assert_not_awaited()

    asyncio.run(run())


def test_membership_middleware_prompts_user_to_choose_language():
    async def run():
        event = _middleware_message(123)
        handler = AsyncMock()
        store = SimpleNamespace(get_lang=AsyncMock(return_value=None))
        bot = SimpleNamespace(get_chat_member=AsyncMock())
        middleware = MembershipGateMiddleware()
        answer = AsyncMock()

        with patch.object(Message, "answer", answer):
            await middleware(
                handler,
                event,
                {
                    "settings": SimpleNamespace(ADMIN_IDS=""),
                    "store": store,
                    "bot": bot,
                },
            )

        handler.assert_not_awaited()
        answer.assert_awaited_once()
        assert "reply_markup" in answer.await_args.kwargs
        bot.get_chat_member.assert_not_awaited()

    asyncio.run(run())


def test_membership_middleware_blocks_customer_who_has_not_joined():
    async def run():
        event = _middleware_message(123)
        handler = AsyncMock()
        store = SimpleNamespace(
            get_lang=AsyncMock(return_value="en"),
            membership_verified_at=AsyncMock(return_value=None),
            clear_membership_verified=AsyncMock(),
            mark_membership_verified=AsyncMock(),
        )
        bot = SimpleNamespace(
            get_chat_member=AsyncMock(
                side_effect=[
                    SimpleNamespace(status="member", is_member=True),
                    SimpleNamespace(status="left", is_member=False),
                    SimpleNamespace(status="member", is_member=True),
                ]
            )
        )
        settings = SimpleNamespace(
            ADMIN_IDS="",
            CHANNEL1="https://t.me/discountedtele",
            CHANNEL2="https://t.me/brocodeservicee",
            LOGS_URL="https://t.me/brocodeactivity",
        )
        middleware = MembershipGateMiddleware()
        answer = AsyncMock()

        with patch.object(Message, "answer", answer):
            await middleware(
                handler,
                event,
                {"settings": settings, "store": store, "bot": bot},
            )

        handler.assert_not_awaited()
        answer.assert_awaited_once()
        markup = answer.await_args.kwargs["reply_markup"]
        urls = [
            button.url
            for row in markup.inline_keyboard
            for button in row
            if button.url
        ]
        assert urls == ["https://t.me/brocodeservicee"]
        store.clear_membership_verified.assert_awaited_once_with(123)

    asyncio.run(run())


def test_membership_middleware_allows_customer_who_joined_both():
    async def run():
        event = _middleware_message(123)
        handler = AsyncMock(return_value="allowed")
        store = SimpleNamespace(
            get_lang=AsyncMock(return_value="en"),
            membership_verified_at=AsyncMock(return_value=None),
            mark_membership_verified=AsyncMock(),
            clear_membership_verified=AsyncMock(),
        )
        bot = SimpleNamespace(
            get_chat_member=AsyncMock(
                side_effect=[
                    SimpleNamespace(status="member", is_member=True),
                    SimpleNamespace(status="administrator", is_member=True),
                    SimpleNamespace(status="creator", is_member=True),
                ]
            )
        )
        settings = SimpleNamespace(
            ADMIN_IDS="",
            CHANNEL1="https://t.me/discountedtele",
            CHANNEL2="https://t.me/brocodeservicee",
            LOGS_URL="https://t.me/brocodeactivity",
        )
        middleware = MembershipGateMiddleware()

        result = await middleware(
            handler,
            event,
            {"settings": settings, "store": store, "bot": bot},
        )

        assert result == "allowed"
        handler.assert_awaited_once()
        store.mark_membership_verified.assert_awaited_once_with(
            123, store.mark_membership_verified.await_args.args[1]
        )

    asyncio.run(run())
def test_membership_middleware_allows_language_callback():
    from aiogram.types import CallbackQuery

    async def run():
        user = User.model_construct(id=123, is_bot=False, first_name="Test")
        event = CallbackQuery.model_construct(
            id="callback-1",
            from_user=user,
            chat_instance="instance",
            data="lang:en",
        )
        handler = AsyncMock(return_value="language-selected")
        store = SimpleNamespace(get_lang=AsyncMock())
        bot = SimpleNamespace(get_chat_member=AsyncMock())
        middleware = MembershipGateMiddleware()

        result = await middleware(
            handler,
            event,
            {
                "settings": SimpleNamespace(ADMIN_IDS=""),
                "store": store,
                "bot": bot,
            },
        )

        assert result == "language-selected"
        handler.assert_awaited_once()
        store.get_lang.assert_not_awaited()
        bot.get_chat_member.assert_not_awaited()

    asyncio.run(run())
