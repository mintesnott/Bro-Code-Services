import re
import string

from bot.texts import (
    LANGS,
    MENU_LABELS,
    METHODS,
    TEXTS,
    category_icon,
    instruction_text,
    money,
    order_items_text,
    progress_line,
    order_status_label,
    status_label,
    t,
)
from bot.visual import emoji_id


def _placeholders(template: str) -> set[str]:
    return {name for _, name, _, _ in string.Formatter().parse(template) if name}


def test_both_languages_have_exactly_the_same_keys():
    assert set(TEXTS["en"]) == set(TEXTS["am"])


def test_placeholders_match_between_languages():
    for key in TEXTS["en"]:
        assert _placeholders(TEXTS["en"][key]) == _placeholders(TEXTS["am"][key]), key


def test_methods_are_defined_for_every_language():
    for lang in LANGS:
        assert set(METHODS[lang]) == {"telebirr", "cbe_birr", "bank_transfer", "wallet"}


def test_wallet_deposit_prompts_require_the_correct_evidence_type():
    for lang in LANGS:
        bank_transfer_prompt = t(
            lang, "wallet_deposit_bank_transfer_reference_prompt"
        )
        telebirr_prompt = t(lang, "wallet_deposit_reference_prompt")
        invalid_cbe_link = t(lang, "wallet_deposit_invalid_cbe_receipt_link")

        assert "HTTPS" in bank_transfer_prompt
        assert "receipt" in bank_transfer_prompt.lower() or "ደረሰኝ" in bank_transfer_prompt
        assert "HTTPS" in invalid_cbe_link
        assert "4–100" in telebirr_prompt


def test_every_status_has_a_label_in_both_languages():
    for lang in LANGS:
        for status in ("pending_payment", "payment_submitted", "paid", "processing", "completed", "cancelled", "expired", "refunded"):
            assert not status_label(lang, status).startswith("status_")


def test_money_always_has_two_decimals():
    assert money("2600") == "2600.00" and money("5.5") == "5.50" and money("1000.00") == "1000.00"


def _instruction(lang, method="telebirr", amount="2600.00", cap="1000"):
    return instruction_text(
        lang, order_number="BC-ABCDEFGH", item="Telegram Premium 12 Months", amount=amount, method=method,
        accounts=[{"account_number": "0911000000", "account_name": "Test <Name>", "instructions": None}],
        cap=cap, hold_minutes=30,
    )


def test_payment_instruction_contains_the_essentials_in_both_languages():
    for lang in LANGS:
        for method in ("telebirr", "cbe_birr", "bank_transfer"):
            text = _instruction(lang, method)
            assert "BC-ABCDEFGH" in text and "2600.00" in text
            assert "<code>0911000000</code>" in text          # tap-to-copy account number
            assert "Test &lt;Name&gt;" in text                  # admin/user text is escaped
            assert "<blockquote>" in text and "30" in text



def test_bank_transfer_explains_telebirr_to_cbe_reference_in_both_languages():
    english = _instruction("en", method="bank_transfer")
    amharic = _instruction("am", method="bank_transfer")

    assert "CBE Bank transaction number" in english
    assert "<b>FT</b>" in english
    assert "<b>DL</b>" in english
    assert "full Telebirr SMS" in english

    assert "CBE Bank" in amharic
    assert "<b>FT</b>" in amharic
    assert "<b>DL</b>" in amharic

    for method in ("telebirr", "cbe_birr"):
        assert "CBE Bank transaction number" not in _instruction("en", method=method)
        assert "<b>FT</b>" not in _instruction("am", method=method)


def test_automatic_verification_threshold_boundary():
    # Exactly 30,000 ETB is eligible for automatic verification.
    at_limit = _instruction("en", amount="30000.00", cap="30000")
    assert "usually instant" in at_limit

    # Any amount above the limit must be checked by the team.
    above_limit = _instruction("en", amount="30000.01", cap="30000")
    assert "30000.00" in above_limit
    assert "usually instant" not in above_limit

    # Smaller payments remain eligible for automatic verification.
    below_limit = _instruction("en", amount="500.00", cap="30000")
    assert "usually instant" in below_limit


def test_multiple_accounts_are_all_listed():
    text = instruction_text(
        "en", order_number="BC-X", item="Item", amount="5", method="telebirr",
        accounts=[{"account_number": "0911000001", "account_name": "A"}, {"account_number": "0911000002", "account_name": "B"}],
        cap="1000", hold_minutes=30,
    )
    assert "0911000001" in text and "0911000002" in text


def test_order_items_text_and_unknown_language_falls_back_to_english():
    assert order_items_text({"items": [{"product_name": "A", "quantity": 1}, {"product_name": "B", "quantity": 2}]}) == "A, B × 2"
    assert t("xx", "btn_shop") == TEXTS["en"]["btn_shop"]


def test_telegram_html_stays_balanced_in_every_text():
    for lang in LANGS:
        for key, text in TEXTS[lang].items():
            for tag in ("b", "i", "code", "blockquote"):
                assert text.count(f"<{tag}>") == text.count(f"</{tag}>"), (lang, key, tag)
            assert text.count("<tg-emoji ") == text.count("</tg-emoji>"), (lang, key, "tg-emoji")


def test_progress_tracker_follows_the_order_status():
    pending_id = f'emoji-id="{emoji_id("pending_yellow")}"'
    empty_id = f'emoji-id="{emoji_id("progress_empty")}"'
    success_id = f'emoji-id="{emoji_id("success")}"'

    pending = progress_line("en", "pending_payment").splitlines()
    assert pending[0].startswith("<tg-emoji ")
    assert pending_id in pending[0]
    assert pending[1].count(empty_id) == 1
    assert pending[2].count(empty_id) == 1

    paid = progress_line("en", "paid").splitlines()
    assert success_id in paid[0]
    assert pending_id in paid[1]
    assert empty_id in paid[2]

    completed = progress_line("en", "completed")
    assert completed.count(success_id) == 3
    assert progress_line("en", "cancelled") == ""
    assert progress_line("am", "expired") == ""


def test_icons_are_picked_from_the_name_as_custom_emojis():
    expected = {
        "Telegram Premium": "telegram_premium",
        "Spotify 1 Month": "spotify",
        "ChatGPT Plus": "chatgpt",
        "Mega Data 5GB": "data",
        "Something unknown": "store",
    }
    for name, icon in expected.items():
        assert f'emoji-id="{emoji_id(icon)}"' in category_icon(name)

    assert f'emoji-id="{emoji_id("store")}"' in category_icon(None)
    assert f'emoji-id="{emoji_id("categories")}"' in category_icon(
        "Something unknown", "categories"
    )


def test_menu_labels_cover_both_languages_and_never_clash():
    assert set(MENU_LABELS) >= {"shop", "orders", "pending", "profile", "support", "help"}
    for action, labels in MENU_LABELS.items():
        assert len(labels) == 2, action                      # one label per language
    everything = [label for labels in MENU_LABELS.values() for label in labels]
    assert len(everything) == len(set(everything))


def test_selected_customer_messages_use_registered_custom_emoji():
    expected = {
        "welcome": "brand",
        "menu_title": "brand",
        "shop_title": "store",
        "order_created": "success",
        "pay_title": "payments",
        "pay_important": "warning",
        "proof_verified": "success",
        "proof_pending": "pending",
        "proof_review": "pending",
        "n_paid": "status_paid",
        "n_review": "pending",
        "n_processing": "processing",
        "n_completed": "celebration",
        "campaigns_title": "featured",
    }
    for lang in LANGS:
        for key, name in expected.items():
            assert f'emoji-id="{emoji_id(name)}"' in TEXTS[lang][key], (lang, key)


def test_payment_instructions_use_registered_method_icons():
    expected = {
        "telebirr": "telebirr",
        "cbe_birr": "cbe_birr",
        "bank_transfer": "bank_transfer",
    }
    for lang in LANGS:
        for method, name in expected.items():
            assert f'emoji-id="{emoji_id(name)}"' in _instruction(lang, method)

def test_help_support_and_policies_explain_campaign_rules():
    for lang in LANGS:
        help_text = TEXTS[lang]["help"]
        support_text = TEXTS[lang]["support"]
        policies = TEXTS[lang]["policies"]

        assert "Campaign" in help_text or "ዘመቻ" in help_text
        assert "{support}" in help_text
        assert "{contact}" in support_text
        assert "{cap}" in support_text
        assert "PIN" in support_text
        assert "digit_6" not in policies

    policies_en = TEXTS["en"]["policies"]
    assert "minimum purchase" in policies_en
    assert "minimum number of paid orders" in policies_en
    assert "maximum discount" in policies_en
    assert "Registration alone does not qualify" in policies_en
    assert (
        "Ordinary airtime or data purchases count only when that service "
        "is listed as eligible" in policies_en
    )



def test_help_support_and_policies_explain_campaign_and_referral_rules():
    en = TEXTS["en"]
    am = TEXTS["am"]

    assert "discount campaigns" in en["help"]
    assert "referral campaigns" in en["help"]
    assert "register through your campaign invite link" in en["help"]
    assert "Registration alone does not qualify" in en["help"]
    assert "Airtime or data purchases count only if" in en["help"]

    assert "የቅናሽ ዘመቻዎች" in am["help"]
    assert "የሪፈራል ዘመቻዎች" in am["help"]
    assert "መመዝገብ ብቻውን በቂ አይደለም" in am["help"]
    assert "ብቁ ተብሎ ከተዘረዘረ" in am["help"]

    assert "minimum purchase" in en["policies"]
    assert "minimum number of paid orders" in en["policies"]
    assert "maximum discount" in en["policies"]
    assert "limited number of claims" in en["policies"]
    assert "service listed as eligible" in en["policies"]

    assert "ዝቅተኛ የግዢ መጠን" in am["policies"]
    assert "ከፍተኛ የቅናሽ ገደብ" in am["policies"]
    assert "ብቁ ተብሎ ከተዘረዘረ" in am["policies"]

    assert "transaction reference" in en["support"]
    assert "Please do not send passwords, PINs" in en["support"]
    assert "የግብይት ቁጥሩን" in am["support"]
    assert "PIN" in am["support"]


def test_order_detail_preserves_bold_status_and_non_nested_custom_emojis():
    for lang in LANGS:
        for status in (
            "pending_payment", "payment_submitted", "paid",
            "processing", "completed", "cancelled", "expired", "refunded",
        ):
            expected_status = status_label(lang, status)
            formatted_status = order_status_label(lang, status)

            if expected_status.startswith("<tg-emoji"):
                assert formatted_status.startswith("<tg-emoji")
                assert "</tg-emoji> <b>" in formatted_status
                assert formatted_status.endswith("</b>")
                assert not formatted_status.startswith("<b>")
            else:
                assert formatted_status == f"<b>{expected_status}</b>"

            rendered = t(
                lang,
                "order_detail",
                order="BC-TEST1234",
                items="Test product",
                total="100.00",
                status=formatted_status,
                progress=progress_line(lang, status),
            )

            assert formatted_status in rendered
            assert f"Current status: {formatted_status}" in rendered or (
                lang != "en" and formatted_status in rendered
            )

            opening_tags = formatted_status.count("<tg-emoji")
            closing_tags = formatted_status.count("</tg-emoji>")
            assert opening_tags == closing_tags
            assert "<b><tg-emoji" not in formatted_status
            assert not __import__("re").search(
                r"<tg-emoji\b[^>]*>(?:(?!</tg-emoji>).)*<tg-emoji\b",
                formatted_status,
                flags=__import__("re").DOTALL,
            )
