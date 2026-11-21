import asyncio
import tempfile
from pathlib import Path

from bot.admin_text import parse_ids, render_admin_card, render_review_alert
from bot.logs import channel_target, log_message, mask
from bot.store import Store
from bot.visual import emoji_id

DETAIL = {
    "order_number": "BC-7K2M9XQ4", "status": "paid", "total_amount": "2600.00", "currency": "ETB",
    "items": [{"product_name": "Telegram Premium 12 Months <b>", "quantity": 1,
               "customer_input": {"telegram_username": "@abebe_k"}}],
    "customer": {"full_name": "Abebe K", "telegram_username": "abebe_k", "telegram_id": 455017456},
    "payments": [{"method": "cbe_birr", "status": "verified", "verification_method": "auto",
                  "claimed_reference": "DJK12AB345C", "admin_note": None, "review_reason": None}],
}


def test_admin_card_has_everything_needed_to_deliver():
    card = render_admin_card(DETAIL)
    assert "PAID" in card and "BC-7K2M9XQ4" in card
    assert "Telegram username: <code>@abebe_k</code>" in card      # where to deliver it, tap-to-copy
    assert "2600.00 ETB" in card and "CBE Birr" in card and "verified automatically" in card
    assert "DJK12AB345C" in card and "455017456" in card and "@abebe_k" in card
    assert "&lt;b&gt;" in card                                      # product names are escaped
    assert f'emoji-id="{emoji_id("payments")}"' in card


def test_admin_card_status_headers_and_override_warning():
    processing = render_admin_card({**DETAIL, "status": "processing"})
    completed = render_admin_card({**DETAIL, "status": "completed"})
    assert "IN PROGRESS" in processing
    assert "DELIVERED" in completed
    assert f'emoji-id="{emoji_id("processing")}"' in processing
    assert f'emoji-id="{emoji_id("success")}"' in completed
    override = {**DETAIL, "payments": [{**DETAIL["payments"][0], "verification_method": "override"}]}
    assert "no bank proof" in render_admin_card(override)


def test_review_alert_explains_why():
    detail = {**DETAIL, "status": "payment_submitted",
              "payments": [{"method": "telebirr", "status": "needs_review", "claimed_reference": "X1234567",
                            "review_reason": "Amount mismatch: expected 5.00 ETB, received 4.00 ETB"}]}
    alert = render_review_alert(detail)
    assert "needs review" in alert and "Amount mismatch" in alert and "BC-7K2M9XQ4" in alert
    assert f'emoji-id="{emoji_id("warning")}"' in alert


def test_admin_ids_require_valid_unique_positive_integers():
    assert parse_ids("123, 456, 789") == {123, 456, 789}
    assert parse_ids("") == set()
    assert parse_ids(None) == set()
    assert parse_ids("abc, 12x, 5") == set()
    assert parse_ids("123;456") == set()
    assert parse_ids("123,123") == set()
    assert parse_ids("0,123") == set()
    assert parse_ids("-123,456") == set()
    assert parse_ids("123,,456") == set()


def test_public_log_masks_private_details():
    assert mask(455017456) == "455***56" and mask("BC-7K2M9XQ4") == "BC-***Q4" and mask(123) == "123"
    text = log_message("pending", {"order_number": "BC-7K2M9XQ4", "total_amount": "500",
                                   "items": [{"product_name": "Gemini Plus", "quantity": 2}]}, 455017456)
    assert "New Pending Order" in text and "455***56" in text and "BC-***Q4" in text and "QTY: 2" in text
    assert "455017456" not in text and "BC-7K2M9XQ4" not in text and "500.00 ETB" in text
    assert "New Purchase" in log_message("purchase", {"order_number": "BC-1", "total_amount": "5", "items": []}, 1)


def test_channel_target_accepts_ids_and_usernames():
    assert channel_target("-1001234567890") == -1001234567890
    assert channel_target("@my_channel") == "@my_channel"
    assert channel_target("") is None and channel_target("  ") is None


def test_exactly_once_keys_survive_in_the_store():
    async def scenario():
        with tempfile.TemporaryDirectory() as folder:
            path = str(Path(folder) / "state.db")
            store = Store(path)
            assert await store.seen("paid:BC-1") is False
            await store.mark("paid:BC-1")
            await store.mark("paid:BC-1")          # marking twice is harmless
            assert await store.seen("paid:BC-1") is True
            assert await Store(path).seen("paid:BC-1") is True   # still there after a restart
            assert await store.seen("paid:BC-2") is False
    asyncio.run(scenario())
