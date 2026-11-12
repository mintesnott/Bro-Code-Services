import string

from bot.texts import LANGS, METHODS, TEXTS, instruction_text, money, order_items_text, status_label, t


def _placeholders(template: str) -> set[str]:
    return {name for _, name, _, _ in string.Formatter().parse(template) if name}


def test_both_languages_have_exactly_the_same_keys():
    assert set(TEXTS["en"]) == set(TEXTS["am"])


def test_placeholders_match_between_languages():
    for key in TEXTS["en"]:
        assert _placeholders(TEXTS["en"][key]) == _placeholders(TEXTS["am"][key]), key


def test_methods_are_defined_for_every_language():
    for lang in LANGS:
        assert set(METHODS[lang]) == {"telebirr", "cbe_birr", "bank_transfer"}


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
            assert "➿" * 13 in text and "30" in text


def test_large_payments_are_honest_about_manual_checking():
    assert "1000.00" in _instruction("en", amount="2600.00", cap="1000")           # manual-check rule shown
    assert "usually instant" not in _instruction("en", amount="2600.00", cap="1000")
    assert "usually instant" in _instruction("en", amount="500.00", cap="1000")    # automatic rule shown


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
