import pytest

from bot.keyboards import main_reply_kb, menu_kb, orders_kb
from bot.texts import status_label, t
from bot.visual import button_text, emoji_id


@pytest.mark.parametrize("lang", ["en", "am"])
def test_main_keyboard_has_five_compact_rows(lang):
    markup = main_reply_kb(lang)

    assert len(markup.keyboard) == 5
    assert len(markup.keyboard[-1]) == 2
    assert markup.keyboard[-1][0].text == button_text(t(lang, "btn_campaigns"))
    assert markup.keyboard[-1][1].text == button_text(t(lang, "btn_referrals"))

    buttons = [button for row in markup.keyboard for button in row]

    assert len(buttons) == 10
    assert all(
        button.icon_custom_emoji_id
        and button.icon_custom_emoji_id.isdigit()
        for button in buttons
    )

    assert [button.style for button in buttons] == [
        "primary", "primary",
        "primary", "primary",
        "primary", "primary",
        "primary", "primary",
        "success", "success",
    ]


@pytest.mark.parametrize("lang", ["en", "am"])
def test_inline_menu_preserves_navigation_callbacks(lang):
    markup = menu_kb(lang)
    callbacks = {
        button.callback_data
        for row in markup.inline_keyboard
        for button in row
    }

    assert len(markup.inline_keyboard) == 5
    assert callbacks == {
        "menu:shop",
        "menu:orders",
        "menu:pending",
        "menu:profile",
        "menu:support",
        "menu:help",
        "menu:language",
        "menu:policies",
        "menu:campaigns",
        "menu:referrals",
    }


@pytest.mark.parametrize("lang", ["en", "am"])
def test_campaign_claim_success_uses_real_line_breaks(lang):
    message = t(lang, "campaign_claim_success", code="TEST-CODE")

    assert r"\n" not in message
    assert "\n" in message
    assert "TEST-CODE" in message

@pytest.mark.parametrize("lang", ["en", "am"])
def test_inline_menu_uses_intentional_button_styles(lang):
    markup = menu_kb(lang)
    buttons = {
        button.callback_data: button
        for row in markup.inline_keyboard
        for button in row
    }

    assert buttons["menu:shop"].style == "primary"
    assert buttons["menu:orders"].style == "primary"
    assert buttons["menu:campaigns"].style == "success"
    assert buttons["menu:referrals"].style == "success"
    for callback in (
        "menu:pending",
        "menu:profile",
        "menu:support",
        "menu:help",
        "menu:language",
        "menu:policies",
    ):
        assert buttons[callback].style == "primary"



@pytest.mark.parametrize("lang", ["en", "am"])
@pytest.mark.parametrize(
    ("status", "icon"),
    [
        ("pending_payment", "pending"),
        ("payment_submitted", "pending"),
        ("paid", "status_paid"),
        ("processing", "processing"),
        ("completed", "celebration"),
        ("cancelled", "status_cancelled"),
        ("expired", "status_expired"),
    ],
)
def test_order_buttons_use_custom_icons_without_html_markup(lang, status, icon):
    order = {"order_number": "BC-TEST", "status": status}
    markup = orders_kb(lang, [order])
    button = markup.inline_keyboard[0][0]

    expected_label = button_text(status_label(lang, status))

    assert button.text == f"BC-TEST · {expected_label}"
    assert "<tg-emoji" not in button.text
    assert "</tg-emoji>" not in button.text
    assert button.icon_custom_emoji_id == emoji_id(icon)
    assert button.callback_data == "order:BC-TEST"
