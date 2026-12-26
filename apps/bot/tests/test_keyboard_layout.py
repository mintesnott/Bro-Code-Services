import pytest

from bot.keyboards import (
    available_products_kb,
    back_menu_kb,
    back_orders_kb,
    channels_kb,
    logs_kb,
    main_reply_kb,
    order_actions_kb,
    orders_kb,
    profile_kb,
    subscription_gate_kb,
)
from bot.texts import status_label, t
from bot.visual import button_text, emoji_id


@pytest.mark.parametrize("lang", ["en", "am"])
def test_main_keyboard_has_five_compact_rows(lang):
    markup = main_reply_kb(lang)

    assert len(markup.keyboard) == 5
    assert len(markup.keyboard[3]) == 2
    assert len(markup.keyboard[-1]) == 1
    assert markup.keyboard[-1][0].text == button_text(t(lang, "btn_campaigns"))

    buttons = [button for row in markup.keyboard for button in row]
    assert len(buttons) == 9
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
        "success",
    ]
    assert markup.keyboard[3][0].text == button_text(t(lang, "btn_logs"))
    assert markup.keyboard[3][1].text == button_text(t(lang, "btn_channel"))
    assert all(button.text != button_text(t(lang, "btn_policies")) for button in buttons)
    assert all(button.text != button_text(t(lang, "btn_language")) for button in buttons)


@pytest.mark.parametrize("lang", ["en", "am"])
def test_campaign_claim_success_uses_real_line_breaks(lang):
    message = t(lang, "campaign_claim_success", code="TEST-CODE")

    assert r"\n" not in message
    assert "\n" in message
    assert "TEST-CODE" in message

@pytest.mark.parametrize("lang", ["en", "am"])
def test_persistent_menu_replaces_inline_main_menu(lang):
    markup = main_reply_kb(lang)
    buttons = [button for row in markup.keyboard for button in row]

    assert markup.is_persistent is True
    assert len(buttons) == 9
    assert buttons[-1].text == button_text(t(lang, "btn_campaigns"))
    assert all(button.text != button_text(t(lang, "btn_language")) for button in buttons)


@pytest.mark.parametrize("lang", ["en", "am"])
def test_logs_and_channel_links_use_custom_emojis(lang):
    logs_button = logs_kb(lang, "https://t.me/example_logs").inline_keyboard[0][0]
    assert logs_button.url == "https://t.me/example_logs"
    assert logs_button.icon_custom_emoji_id == emoji_id("logs")

    channels = channels_kb(
        lang,
        "https://t.me/example_channel",
        "https://t.me/example_services",
    )
    channel_buttons = [
        button for row in channels.inline_keyboard for button in row if button.url
    ]
    assert [button.url for button in channel_buttons] == [
        "https://t.me/example_channel",
        "https://t.me/example_services",
    ]
    assert [button.icon_custom_emoji_id for button in channel_buttons] == [
        emoji_id("channel_one"),
        emoji_id("channel_two"),
    ]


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

    assert button.text == button_text(f"BC-TEST {chr(183)} {expected_label}")
    assert "<tg-emoji" not in button.text
    assert "</tg-emoji>" not in button.text
    assert button.icon_custom_emoji_id == emoji_id(icon)
    assert button.callback_data == "order:BC-TEST"


@pytest.mark.parametrize("lang", ["en", "am"])
def test_pending_orders_navigation_preserves_list_context(lang):
    order = {"order_number": "BC-TEST", "status": "pending_payment"}

    pending_markup = orders_kb(lang, [order], pending_view=True)
    pending_buttons = [
        button for row in pending_markup.inline_keyboard for button in row
    ]
    assert pending_buttons[0].callback_data == "pendingorder:BC-TEST"
    assert pending_buttons[-1].callback_data == "menu:home"
    assert pending_buttons[-1].icon_custom_emoji_id == emoji_id("navigation")

    empty_back = back_orders_kb(lang).inline_keyboard[0][0]
    assert empty_back.callback_data == "menu:orders"
    assert empty_back.icon_custom_emoji_id == emoji_id("back")

    pending_detail_back = order_actions_kb(
        lang, order, pending_view=True
    ).inline_keyboard[-1][0]
    assert pending_detail_back.callback_data == "menu:pending"

    regular_detail_back = order_actions_kb(
        lang, order
    ).inline_keyboard[-1][0]
    assert regular_detail_back.callback_data == "menu:orders"

@pytest.mark.parametrize("lang", ["en", "am"])
def test_profile_menu_has_green_my_rewards_button(lang):
    markup = profile_kb(lang)
    buttons = {
        button.callback_data: button
        for row in markup.inline_keyboard
        for button in row
    }

    assert "menu:rewards" in buttons
    assert buttons["menu:rewards"].style == "success"
    assert "menu:recipients" in buttons
    assert buttons["menu:language"].style is None
    assert buttons["menu:home"].style is None

@pytest.mark.parametrize("lang", ["en", "am"])
def test_back_menu_keyboard_has_shop_back_and_main_menu(lang):
    markup = back_menu_kb(lang)

    assert len(markup.inline_keyboard) == 2
    back_button = markup.inline_keyboard[0][0]
    menu_button = markup.inline_keyboard[1][0]

    assert back_button.text == button_text(t(lang, "btn_back"))
    assert back_button.callback_data == "menu:shop"
    assert back_button.icon_custom_emoji_id == emoji_id("back")

    assert menu_button.text == button_text(t(lang, "btn_menu"))
    assert menu_button.callback_data == "menu:home"
    assert menu_button.icon_custom_emoji_id == emoji_id("navigation")


@pytest.mark.parametrize(
    ("membership_results", "expected_urls"),
    [
        ((True, True, True), []),
        ((False, True, True), ["https://t.me/example_channel"]),
        ((True, False, True), ["https://t.me/example_services"]),
        ((True, True, False), ["https://t.me/example_activity"]),
        ((False, False, False), [
            "https://t.me/example_channel",
            "https://t.me/example_services",
            "https://t.me/example_activity",
        ]),
    ],
)
def test_subscription_gate_shows_only_unjoined_destinations(
    membership_results, expected_urls
):
    markup = subscription_gate_kb(
        "en",
        "https://t.me/example_channel",
        "https://t.me/example_services",
        "https://t.me/example_activity",
        membership_results,
    )
    buttons = [button for row in markup.inline_keyboard for button in row]
    join_urls = [button.url for button in buttons if button.url]

    assert join_urls == expected_urls
    assert buttons[-1].callback_data == "membership:verify"

@pytest.mark.parametrize("lang", ["en", "am"])
def test_available_products_keyboard_has_shop_and_menu(lang):
    markup = available_products_kb(lang)

    assert len(markup.inline_keyboard) == 2
    shop_button = markup.inline_keyboard[0][0]
    menu_button = markup.inline_keyboard[1][0]

    assert shop_button.text == button_text(t(lang, "btn_go_to_shop"))
    assert shop_button.callback_data == "menu:shop"
    assert shop_button.icon_custom_emoji_id == emoji_id("store")

    assert menu_button.text == button_text(t(lang, "btn_menu"))
    assert menu_button.callback_data == "menu:home"
    assert menu_button.icon_custom_emoji_id == emoji_id("navigation")
