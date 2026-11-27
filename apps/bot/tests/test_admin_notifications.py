import asyncio
import tempfile
from pathlib import Path
from types import SimpleNamespace

from bot.admin_notify import deliver_outbox, notify_review
from bot.notifier import run_once
from bot.store import Store


DETAIL = {
    "order_number": "BC-7K2M9XQ4",
    "status": "paid",
    "total_amount": "2600.00",
    "currency": "ETB",
    "items": [
        {
            "product_name": "Telegram Premium",
            "quantity": 1,
            "customer_input": {},
        }
    ],
    "customer": {
        "full_name": "Abebe K",
        "telegram_username": "abebe_k",
        "telegram_id": 455017456,
    },
    "payments": [
        {
            "method": "cbe_birr",
            "status": "verified",
            "verification_method": "auto",
            "claimed_reference": "DJK12AB345C",
            "admin_note": None,
            "review_reason": None,
        }
    ],
}


class FakeBot:
    def __init__(self, failing_ids=None):
        self.messages = []
        self.failing_ids = set(failing_ids or [])

    async def send_message(self, chat_id, text, reply_markup=None):
        if chat_id in self.failing_ids:
            raise RuntimeError("simulated Telegram failure")
        self.messages.append(
            {"chat_id": chat_id, "text": text, "reply_markup": reply_markup}
        )


class FakeBackend:
    def __init__(self, claimed=None, review_detail=None):
        self.claimed = claimed or []
        self.review_detail = review_detail or DETAIL
        self.sent_acks = []
        self.failed_acks = []
        self.review_requests = []

    async def claim_admin_outbox(self, limit=20):
        return self.claimed[:limit]

    async def claim_campaign_event_outbox(self, limit=20):
        return []

    async def acknowledge_admin_outbox_sent(self, outbox_id, lease_token):
        self.sent_acks.append((outbox_id, lease_token))
        return {"status": "sent"}

    async def fail_admin_outbox(self, outbox_id, lease_token, error):
        self.failed_acks.append((outbox_id, lease_token, error))
        return {"status": "pending"}

    async def admin_review_order(self, order_number, admin_telegram_id):
        self.review_requests.append((order_number, admin_telegram_id))
        return self.review_detail


def make_outbox(admin_id=9002):
    return {
        "outbox_id": "outbox-123",
        "lease_token": "lease-456",
        "assigned_admin_telegram_id": admin_id,
        "attempts": 1,
        "order": DETAIL,
    }


def test_paid_outbox_sends_only_to_assigned_admin_and_acknowledges():
    async def scenario():
        bot = FakeBot()
        backend = FakeBackend(claimed=[make_outbox()])
        settings = SimpleNamespace(ADMIN_IDS="9001,9002,9003")

        await deliver_outbox(bot, backend, settings)

        assert len(bot.messages) == 1
        assert bot.messages[0]["chat_id"] == 9002
        assert "BC-7K2M9XQ4" in bot.messages[0]["text"]
        assert backend.sent_acks == [("outbox-123", "lease-456")]
        assert backend.failed_acks == []

    asyncio.run(scenario())


def test_paid_outbox_failure_is_reported_for_retry():
    async def scenario():
        bot = FakeBot(failing_ids={9002})
        backend = FakeBackend(claimed=[make_outbox()])
        settings = SimpleNamespace(ADMIN_IDS="9001,9002,9003")

        await deliver_outbox(bot, backend, settings)

        assert bot.messages == []
        assert backend.sent_acks == []
        assert len(backend.failed_acks) == 1
        outbox_id, lease_token, error = backend.failed_acks[0]
        assert outbox_id == "outbox-123"
        assert lease_token == "lease-456"
        assert "RuntimeError" in error

    asyncio.run(scenario())


def test_paid_outbox_ack_failure_does_not_mark_delivery_failed():
    async def scenario():
        class AckFailBackend(FakeBackend):
            async def acknowledge_admin_outbox_sent(self, outbox_id, lease_token):
                raise RuntimeError("simulated backend failure")

        bot = FakeBot()
        backend = AckFailBackend(claimed=[make_outbox()])

        await deliver_outbox(
            bot,
            backend,
            SimpleNamespace(ADMIN_IDS="9001,9002,9003"),
        )

        assert len(bot.messages) == 1
        assert backend.failed_acks == []

    asyncio.run(scenario())


def test_review_alert_is_broadcast_to_all_configured_admins():
    async def scenario():
        with tempfile.TemporaryDirectory() as folder:
            store = Store(str(Path(folder) / "state.db"))
            bot = FakeBot()
            review_detail = {
                **DETAIL,
                "status": "payment_submitted",
                "payments": [
                    {
                        "method": "telebirr",
                        "status": "needs_review",
                        "claimed_reference": "X1234567",
                        "review_reason": "Amount mismatch",
                    }
                ],
            }
            backend = FakeBackend(review_detail=review_detail)
            settings = SimpleNamespace(ADMIN_IDS="9001,9002,9003")

            await notify_review(
                bot, backend, store, settings, "BC-7K2M9XQ4"
            )

            assert {m["chat_id"] for m in bot.messages} == {9001, 9002, 9003}
            assert len(bot.messages) == 3
            assert backend.review_requests == [("BC-7K2M9XQ4", 9001)]
            assert all("needs review" in m["text"] for m in bot.messages)
            assert await store.seen("review:BC-7K2M9XQ4")

    asyncio.run(scenario())


def test_review_alert_does_not_mark_seen_when_every_admin_fails():
    async def scenario():
        with tempfile.TemporaryDirectory() as folder:
            store = Store(str(Path(folder) / "state.db"))
            bot = FakeBot(failing_ids={9001, 9002})
            backend = FakeBackend()
            settings = SimpleNamespace(ADMIN_IDS="9001,9002")

            await notify_review(
                bot, backend, store, settings, "BC-7K2M9XQ4"
            )

            assert bot.messages == []
            assert not await store.seen("review:BC-7K2M9XQ4")

    asyncio.run(scenario())


def test_run_once_delivers_outbox_when_customer_watchlist_is_empty():
    async def scenario():
        with tempfile.TemporaryDirectory() as folder:
            store = Store(str(Path(folder) / "state.db"))
            bot = FakeBot()
            backend = FakeBackend(claimed=[make_outbox()])
            settings = SimpleNamespace(ADMIN_IDS="9001,9002,9003")

            assert await store.watched() == {}

            await run_once(bot, backend, store, settings)

            assert len(bot.messages) == 1
            assert bot.messages[0]["chat_id"] == 9002
            assert backend.sent_acks == [("outbox-123", "lease-456")]

    asyncio.run(scenario())



def test_notifier_recovers_rejected_payment_after_active_window():
    async def scenario():
        from bot.events import state_key

        class RecoveryBackend(FakeBackend):
            def __init__(self):
                super().__init__()
                self.payment_lookups = []

            async def active_orders(self):
                return []

            async def order(self, order_number, telegram_id):
                return {"order_number": order_number, "status": "cancelled"}

            async def latest_payment(self, order_number, telegram_id):
                self.payment_lookups.append((order_number, telegram_id))
                return {"status": "rejected"}

        with tempfile.TemporaryDirectory() as folder:
            store = Store(str(Path(folder) / "state.db"))
            bot = FakeBot()
            backend = RecoveryBackend()
            settings = SimpleNamespace(ADMIN_IDS="9001")

            await store.watch(
                "BC-7K2M9XQ4",
                455017456,
                state_key("payment_submitted", "needs_review"),
            )

            await run_once(bot, backend, store, settings)

            assert backend.payment_lookups == [
                ("BC-7K2M9XQ4", 455017456)
            ]
            assert len(bot.messages) == 1
            assert "payment" in bot.messages[0]["text"].lower()
            assert "rejected" in bot.messages[0]["text"].lower()
            assert "cancelled" in bot.messages[0]["text"].lower()
            assert await store.watched() == {}

    asyncio.run(scenario())
