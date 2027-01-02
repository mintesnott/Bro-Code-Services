import pytest

from bot.keyboards import (
    admin_kb,
    campaigns_kb,
    cart_kb,
    categories_kb,
    category_kb,
    confirm_kb,
    help_kb,
    language_kb,
    methods_kb,
    order_actions_kb,
    pay_kb,
    product_kb,
    profile_kb,
    referral_link_kb,
    support_kb,
)
from bot.texts import t
from bot.visual import (
    EMOJI,
    EMOJI_ALTERNATIVES,
    button_text,
    custom_emoji,
    emoji_fallback,
    emoji_id,
    format_product_name,
    visual_key_for_name,
)


@pytest.mark.parametrize("lang", ["en", "am"])
def test_confirm_and_cancel_buttons_have_correct_styles(lang):
    markup = confirm_kb(lang)
    confirm, cancel = [row[0] for row in markup.inline_keyboard]

    assert confirm.callback_data == "confirm"
    assert confirm.icon_custom_emoji_id == emoji_id("success")
    assert confirm.style == "success"

    assert cancel.callback_data == "flow:cancel"
    assert cancel.icon_custom_emoji_id == emoji_id("warning")
    assert cancel.style == "danger"


def test_custom_emoji_registry_has_valid_ids_and_fallbacks():
    assert {
        "brand",
        "store",
        "products",
        "available_products",
        "usdt",
        "polygon_address",
        "bep20_address",
        "pending_yellow",
        "progress_empty",
    } <= set(EMOJI)
    assert {"cart", "cbe_birr", "rewards", "brand", "support", "campaign_tag"} <= set(EMOJI_ALTERNATIVES)

    for name, (custom_id, fallback) in EMOJI.items():
        assert custom_id.isdigit(), name
        assert fallback
        assert emoji_id(name) == custom_id
        assert emoji_fallback(name) == fallback

    assert emoji_fallback("polygon_address") == "\U0001F7E3"
    assert emoji_fallback("bep20_address") == "\U0001F7E1"


def test_custom_emoji_html_contains_registered_id_and_fallback():
    rendered = custom_emoji("brand")

    assert f'emoji-id="{emoji_id("brand")}"' in rendered
    assert emoji_fallback("brand") in rendered
    assert rendered.startswith("<tg-emoji ")
    assert rendered.endswith("</tg-emoji>")


@pytest.mark.parametrize(
    ("original", "expected"),
    [
        ("🛍 Shop", "Shop"),
        ("📦 My orders", "My orders"),
        ("⏳ Pending payments", "Pending payments"),
        ("🎁 የሪፈራል ሽልማቶች", "የሪፈራል ሽልማቶች"),
    ],
)
def test_button_text_removes_leading_unicode_icon(original, expected):
    assert button_text(original) == expected


def _buttons(markup):
    return [
        button
        for row in markup.inline_keyboard
        for button in row
    ]


@pytest.mark.parametrize(
    ("callback", "icon_name"),
    [
        ("lang:en", "flag_uk"),
        ("lang:am", "flag_ethiopia"),
    ],
)
def test_language_selector_uses_custom_flag_icons(callback, icon_name):
    buttons = _buttons(language_kb())
    button = next(item for item in buttons if item.callback_data == callback)

    assert button.icon_custom_emoji_id == emoji_id(icon_name)
    assert button.text == button_text(button.text)


@pytest.mark.parametrize("lang", ["en", "am"])
def test_profile_language_button_uses_custom_icon(lang):
    button = next(
        button for button in _buttons(profile_kb(lang))
        if button.callback_data == "menu:language"
    )

    assert button.callback_data == "menu:language"
    assert button.icon_custom_emoji_id == emoji_id("language")
    assert button.text == button_text(button.text)


@pytest.mark.parametrize("lang", ["en", "am"])
def test_support_link_uses_custom_support_icon(lang):
    markup = support_kb(lang, "@bropkg")
    button = _buttons(markup)[0]

    assert button.url == "https://t.me/bropkg"
    assert button.icon_custom_emoji_id == emoji_id("support")
    assert button.text == button_text(button.text)


@pytest.mark.parametrize("lang", ["en", "am"])
def test_help_links_keep_their_urls(lang):
    markup = help_kb(lang, {
        "channel": "https://t.me/example_channel",
        "reviews": "https://t.me/example_reviews",
        "logs": "https://t.me/example_logs",
    })
    buttons = [button for button in _buttons(markup) if button.url]

    assert [button.url for button in buttons] == [
        "https://t.me/example_reviews",
    ]
    callbacks = [button.callback_data for button in _buttons(markup)]
    assert "menu:policies" in callbacks
    assert "menu:support" in callbacks


@pytest.mark.parametrize("lang", ["en", "am"])
def test_referral_share_link_uses_custom_icon_and_success_style(lang):
    button = referral_link_kb(
        lang, "https://t.me/example?start=ref_test"
    ).inline_keyboard[0][0]

    assert button.url == "https://t.me/example?start=ref_test"
    assert button.icon_custom_emoji_id == emoji_id("share")
    assert button.style == "success"
    assert button.text == button_text(t(lang, "referral_share"))
    assert "<tg-emoji" not in button.text


@pytest.mark.parametrize("lang", ["en", "am"])
def test_reviews_link_uses_custom_stars_icon_without_markup(lang):
    button = help_kb(lang, {
        "reviews": "https://t.me/example_reviews",
    }).inline_keyboard[0][0]

    assert button.url == "https://t.me/example_reviews"
    assert button.icon_custom_emoji_id == emoji_id("stars")
    assert button.text == button_text(t(lang, "btn_reviews"))
    assert "<tg-emoji" not in button.text


@pytest.mark.parametrize("lang", ["en", "am"])
def test_phase2_action_buttons_use_registered_icons_and_styles(lang):
    claim = _buttons(campaigns_kb(lang, [{"id": 12}]))[0]
    assert claim.callback_data == "campaignclaim:12"
    assert claim.icon_custom_emoji_id == emoji_id("rewards")
    assert claim.style == "success"
    assert claim.text == button_text(claim.text)

    product_buttons = _buttons(product_kb(lang, {
        "id": 25,
        "category_id": 3,
        "available_quantity": 5,
    }))
    buy_myself, gift_product, back, menu = product_buttons

    assert buy_myself.callback_data == "purchase:me:25"
    assert buy_myself.icon_custom_emoji_id == emoji_id("buy_myself")
    assert buy_myself.style == "primary"
    assert buy_myself.text == button_text(buy_myself.text)

    assert gift_product.callback_data == "purchase:gift:25"
    assert gift_product.icon_custom_emoji_id == emoji_id("gift_product")
    assert gift_product.style == "success"
    assert gift_product.text == button_text(gift_product.text)

    assert back.callback_data == "cat:3"
    assert back.icon_custom_emoji_id == emoji_id("back")
    assert menu.callback_data == "menu:home"
    assert menu.icon_custom_emoji_id == emoji_id("navigation")

    payment_buttons = _buttons(
        methods_kb(lang, "ORD-001", ["telebirr", "cbe_birr", "bank_transfer"])
    )
    expected_methods = [
        ("pay:ORD-001:telebirr", "telebirr"),
        ("pay:ORD-001:cbe_birr", "cbe_birr"),
        ("pay:ORD-001:bank_transfer", "bank_transfer"),
    ]

    for button, (callback, icon_name) in zip(payment_buttons, expected_methods):
        assert button.callback_data == callback
        assert button.icon_custom_emoji_id == emoji_id(icon_name)
        assert button.style == "primary"
        assert button.text == button_text(button.text)

    payment_cancel = payment_buttons[-1]
    assert payment_cancel.callback_data == "cancelorder:ORD-001"
    assert payment_cancel.icon_custom_emoji_id == emoji_id("warning")
    assert payment_cancel.style == "danger"

    payment_actions = _buttons(pay_kb(lang, "ORD-001"))
    assert payment_actions[0].callback_data == "paymethods:ORD-001"
    assert payment_actions[0].icon_custom_emoji_id == emoji_id("payments")
    assert payment_actions[0].style == "primary"

    assert payment_actions[1].callback_data == "cancelorder:ORD-001"
    assert payment_actions[1].icon_custom_emoji_id == emoji_id("warning")
    assert payment_actions[1].style == "danger"

    order_actions = _buttons(order_actions_kb(lang, {
        "status": "pending_payment",
        "order_number": "ORD-001",
    }))
    assert order_actions[0].callback_data == "paymethods:ORD-001"
    assert order_actions[0].icon_custom_emoji_id == emoji_id("payments")
    assert order_actions[0].style == "primary"

    assert order_actions[1].callback_data == "cancelorder:ORD-001"
    assert order_actions[1].icon_custom_emoji_id == emoji_id("warning")
    assert order_actions[1].style == "danger"


def test_product_without_stock_has_no_order_action():
    buttons = _buttons(product_kb("en", {
        "id": 25,
        "category_id": 3,
        "available_quantity": 0,
    }))

    assert len(buttons) == 2
    assert buttons[0].callback_data == "cat:3"
    assert buttons[0].icon_custom_emoji_id == emoji_id("back")
    assert buttons[1].callback_data == "menu:home"
    assert buttons[1].icon_custom_emoji_id == emoji_id("navigation")


def test_admin_order_actions_use_correct_icons_and_styles():
    paid_buttons = _buttons(admin_kb("ORD-001", "paid", 12345))

    processing, delivered, message_customer = paid_buttons

    assert processing.callback_data == "adm:proc:ORD-001"
    assert processing.icon_custom_emoji_id == emoji_id("processing")
    assert processing.style == "primary"
    assert processing.text == "Start processing"

    assert delivered.callback_data == "adm:done:ORD-001"
    assert delivered.icon_custom_emoji_id == emoji_id("success")
    assert delivered.style == "success"
    assert delivered.text == "Delivered"

    assert message_customer.url == "tg://user?id=12345"
    assert message_customer.callback_data is None

    processing_buttons = _buttons(admin_kb("ORD-001", "processing"))
    assert len(processing_buttons) == 1
    assert processing_buttons[0].callback_data == "adm:done:ORD-001"
    assert processing_buttons[0].icon_custom_emoji_id == emoji_id("success")
    assert processing_buttons[0].style == "success"



@pytest.mark.parametrize(
    ("name", "default", "expected"),
    [
        ("Telebirr 1GB", "products", "telebirr"),
        ("CBE Bank Transfer", "products", "bank"),
        ("Airtime Recharge", "products", "phone"),
        ("Premium Telegram", "products", "telegram_premium"),
        ("Gift Voucher", "products", "rewards"),
        ("Payment Service", "products", "payments"),
        ("Spotify Premium", "products", "spotify"),
        ("Netflix Subscription", "products", "netflix"),
        ("Internet Data 5GB", "products", "data"),
        ("Tele 5G Package", "products", "5g"),
        ("Mega Data Package", "products", "data"),
        ("Limited Data Package", "products", "limited"),
        ("Unlimited Data Package", "products", "unlimited"),
        ("Voice Package", "products", "voice"),
        ("SIM", "products", "sim"),
        ("SIM Activation", "products", "sim"),
        ("Simulation Service", "products", "products"),
        ("Main Category", "categories", "categories"),
        (None, "categories", "categories"),
    ],
)
def test_catalog_name_icon_resolver(name, default, expected):
    assert visual_key_for_name(name, default=default) == expected


@pytest.mark.parametrize("lang", ["en", "am"])
def test_category_buttons_use_custom_icons_without_unicode_duplicates(lang):
    markup = categories_kb(
        lang,
        [
            {"id": 1, "name": "Telecom"},
            {"id": 2, "name": "Gift Cards"},
        ],
    )
    buttons = _buttons(markup)
    by_callback = {button.callback_data: button for button in buttons}

    expected_label = "Available products" if lang == "en" else "የሚገኙ ምርቶች"
    rows = markup.inline_keyboard
    row_callbacks = [
        [button.callback_data for button in row]
        for row in rows
    ]

    # Category buttons come first.
    assert row_callbacks[0] == ["cat:1", "cat:2"]

    # Available Products is followed by Menu only.
    assert row_callbacks[-2] == ["shop:available"]
    assert row_callbacks[-1] == ["menu:home"]

    available_button = by_callback["shop:available"]
    assert available_button.text == expected_label
    assert available_button.style == "primary"
    assert available_button.icon_custom_emoji_id == emoji_id("available_products")

    assert by_callback["cat:1"].icon_custom_emoji_id == emoji_id("phone")
    assert by_callback["cat:1"].text == "Telecom"
    assert by_callback["cat:2"].icon_custom_emoji_id == emoji_id("rewards")
    assert by_callback["cat:2"].text == "Gift Cards"
    assert by_callback["cat:1"].style is None
    assert by_callback["cat:2"].style is None


@pytest.mark.parametrize("lang", ["en", "am"])
def test_product_list_buttons_use_custom_icons_and_stock_styles(lang):
    markup = category_kb(
        lang,
        {
            "name": "Airtime",
            "children": [{"id": 7, "name": "Airtime"}],
            "products": [
                {
                    "id": 17,
                    "name": "Airtime Recharge",
                    "price": "25.00",
                    "available_quantity": 4,
                },
                {
                    "id": 18,
                    "name": "Spotify Premium",
                    "price": "50.00",
                    "available_quantity": 0,
                },
            ],
            "parent_id": None,
        },
    )
    buttons = {button.callback_data: button for button in _buttons(markup)}

    child = buttons["cat:7"]
    assert child.icon_custom_emoji_id == emoji_id("phone")
    assert child.text == "Airtime"
    assert child.style == "primary"

    available = buttons["prod:17"]
    assert available.icon_custom_emoji_id == emoji_id("phone")
    assert available.style == "success"
    assert "🟢" not in available.text
    assert "Airtime Recharge" in available.text

    unavailable = buttons["prod:18"]
    assert unavailable.icon_custom_emoji_id == emoji_id("spotify")
    assert unavailable.style == "danger"
    assert "🔴" not in unavailable.text
    assert "Spotify Premium" in unavailable.text


def test_generic_product_name_uses_parent_category_icon():
    markup = category_kb(
        "en",
        {
            "name": "Safaricom",
            "children": [],
            "products": [
                {
                    "id": 19,
                    "name": "1GB Bundle",
                    "price": "30.00",
                    "available_quantity": 5,
                },
            ],
            "parent_id": None,
        },
    )
    button = next(
        button for button in _buttons(markup)
        if button.callback_data == "prod:19"
    )

    assert button.icon_custom_emoji_id == emoji_id("data")


def test_usdt_product_name_remains_plain_escaped_text():
    assert format_product_name("10 USDT bundle") == "10 USDT bundle"




def test_product_name_formatter_escapes_other_text():
    assert format_product_name("<Premium>") == "&lt;Premium&gt;"

def test_custom_emoji_registry_has_no_unexpected_duplicate_ids():
    from collections import defaultdict

    names_by_id = defaultdict(set)
    for name, (custom_id, _) in EMOJI.items():
        names_by_id[custom_id].add(name)

    duplicates = {
        custom_id: names
        for custom_id, names in names_by_id.items()
        if len(names) > 1
    }

    assert duplicates == {
        "5377660214096974712": {"store", "products"}
    }


def test_unknown_emoji_name_raises_key_error():
    with pytest.raises(KeyError):
        emoji_id("unknown")

    with pytest.raises(KeyError):
        custom_emoji("unknown")


def test_custom_emoji_fallback_is_html_escaped(monkeypatch):
    monkeypatch.setitem(EMOJI, "test_escape", ("123456789", "<&>"))

    rendered = custom_emoji("test_escape")

    assert rendered == (
        '<tg-emoji emoji-id="123456789">&lt;&amp;&gt;</tg-emoji>'
    )


def test_cart_keyboard_shows_increment_when_stock_is_available():
    markup = cart_kb("en", [{"id": 10, "quantity": 2, "available_quantity": 5}])
    callbacks = [button.callback_data for button in _buttons(markup)]

    assert "cartinc:10" in callbacks
    assert "cartdec:10" in callbacks


def test_cart_keyboard_handles_decimal_serialized_stock():
    markup = cart_kb("en", [{"id": 10, "quantity": 2, "available_quantity": "5.000000"}])
    callbacks = [button.callback_data for button in _buttons(markup)]

    assert "cartinc:10" in callbacks
    assert "cartdec:10" in callbacks


def test_cart_keyboard_hides_increment_when_stock_is_exhausted():
    markup = cart_kb("en", [{"id": 10, "quantity": 5, "available_quantity": 5}])
    callbacks = [button.callback_data for button in _buttons(markup)]

    assert "cartinc:10" not in callbacks
    assert "cartdec:10" in callbacks


def test_cart_keyboard_allows_increment_for_unlimited_stock():
    markup = cart_kb("en", [{"id": 10, "quantity": 2, "available_quantity": None}])
    callbacks = [button.callback_data for button in _buttons(markup)]

    assert "cartinc:10" in callbacks


@pytest.mark.parametrize("lang", ["en", "am"])
@pytest.mark.parametrize("key", ["cart_title", "cart_empty"])
def test_cart_translations_use_real_line_breaks(lang, key):
    rendered = t(
        lang,
        key,
        items="Product × 2",
        subtotal="100.00",
        currency="ETB",
    )

    assert "\\n" not in rendered
    assert "\n" in rendered



def test_welcome_brand_uses_the_new_custom_emoji_id():
    assert emoji_id("brand") == "6271459718896554468"
    assert "bro_code_tag" not in EMOJI

def test_mobile_card_category_shows_starting_price_and_face_value_stock():
    markup = category_kb(
        "en",
        {
            "name": "Others",
            "children": [],
            "products": [
                {
                    "id": 90,
                    "name": "Mobile Cards",
                    "price": "0.00",
                    "pricing_mode": "mobile_card",
                    "available_quantity": 2500,
                }
            ],
        },
    )
    button = _buttons(markup)[0]

    assert "From 50 ETB" in button.text
    assert "2500 ETB face value available" in button.text
    assert "0.00" not in button.text


def test_mobile_card_product_keyboard_does_not_offer_gifting():
    markup = product_kb(
        "en",
        {
            "id": 90,
            "category_id": 8,
            "available_quantity": 2500,
            "pricing_mode": "mobile_card",
        },
    )
    callbacks = [button.callback_data for button in _buttons(markup)]

    assert "purchase:me:90" in callbacks
    assert "purchase:gift:90" not in callbacks


def test_mobile_card_cart_keyboard_offers_amount_edit_not_quantity_controls():
    markup = cart_kb(
        "en",
        [
            {
                "id": 91,
                "quantity": 1,
                "available_quantity": 2300,
                "pricing_mode": "mobile_card",
            }
        ],
    )
    callbacks = [button.callback_data for button in _buttons(markup)]

    assert "carteditamount:91" in callbacks
    assert "cartinc:91" not in callbacks
    assert "cartdec:91" not in callbacks
    assert "cartdel:91" in callbacks


@pytest.mark.parametrize("lang", ["en", "am"])
def test_mobile_card_translations_are_available(lang):
    assert t(lang, "mobile_card_from_price")
    assert t(lang, "mobile_card_stock_available", amount=2500)
    assert t(lang, "mobile_card_edit_amount")
    assert t(lang, "mobile_card_amount_prompt")
    assert t(lang, "mobile_card_amount_invalid")
    assert t(lang, "mobile_card_face_value")
    assert t(lang, "mobile_card_selling_price")
