from decimal import Decimal, InvalidOperation

from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)

from bot.texts import method_label, money, product_money, status_label, t
from bot.visual import button_icon, button_text, visual_key_for_name

# Telegram limits button data to 64 bytes, so buttons carry ids, never names.

METHOD_ICONS = {"telebirr": "telebirr", "cbe_birr": "cbe_birr", "bank_transfer": "bank_transfer", "wallet": "welcome_wallet"}


ORDER_STATUS_ICONS = {
    "pending_payment": "pending",
    "payment_submitted": "pending",
    "paid": "status_paid",
    "processing": "processing",
    "completed": "celebration",
    "cancelled": "status_cancelled",
    "expired": "status_expired",
}


def _btn(
    text: str,
    data: str,
    *,
    icon: str | None = None,
    style: str | None = None,
) -> InlineKeyboardButton:
    """Build an inline button with an optional Premium icon and action style."""
    if icon:
        text = button_text(text)
    return InlineKeyboardButton(
        text=text,
        callback_data=data,
        icon_custom_emoji_id=button_icon(icon) if icon else None,
        style=style,
    )


def _grid(buttons: list[InlineKeyboardButton], per_row: int) -> list[list[InlineKeyboardButton]]:
    return [buttons[i:i + per_row] for i in range(0, len(buttons), per_row)]


def _format_stock_quantity(value: Decimal) -> str:
    rendered = format(value, "f")
    if "." in rendered:
        rendered = rendered.rstrip("0").rstrip(".")
    return rendered


def _markup(rows: list[list[InlineKeyboardButton]]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=rows)



def main_reply_kb(lang: str) -> ReplyKeyboardMarkup:
    """Persistent customer menu displayed above Telegram's message field."""
    icons = {
        "btn_shop": "store",
        "btn_cart": "cart",
        "btn_orders": "orders",
        "btn_wallet": "welcome_wallet",
        "btn_profile": "profile",
        "btn_help": "help",
        "btn_logs": "logs",
        "btn_channel": "channel_menu",
        "btn_campaigns": "featured",
    }
    styles = {
        "btn_shop": "primary",
        "btn_cart": "primary",
        "btn_orders": "primary",
        "btn_wallet": "primary",
        "btn_profile": "primary",
        "btn_help": "primary",
        "btn_logs": "primary",
        "btn_channel": "primary",
        "btn_campaigns": "success",
    }

    def button(key: str) -> KeyboardButton:
        return KeyboardButton(
            text=button_text(t(lang, key)),
            icon_custom_emoji_id=button_icon(icons[key]),
            style=styles.get(key),
        )

    return ReplyKeyboardMarkup(
        keyboard=[
            [button("btn_shop"), button("btn_cart")],
            [button("btn_orders"), button("btn_wallet")],
            [button("btn_profile"), button("btn_help")],
            [button("btn_logs"), button("btn_channel")],
            [button("btn_campaigns")],
        ],
        resize_keyboard=True,
        is_persistent=True,
    )



def language_kb() -> InlineKeyboardMarkup:
    return _markup([[
        _btn("English", "lang:en", icon="flag_uk"),
        _btn("\u12a0\u121b\u122d\u129b", "lang:am", icon="flag_ethiopia"),
    ]])


def logs_kb(lang: str, logs_url: str) -> InlineKeyboardMarkup:
    return _markup([
        [InlineKeyboardButton(text=button_text(t(lang, "btn_logs")), url=logs_url, icon_custom_emoji_id=button_icon("logs"))],
        [_btn(t(lang, "btn_menu"), "menu:home", icon="navigation")],
    ])




def subscription_gate_kb(
    lang: str,
    channel1: str,
    channel2: str,
    channel3: str,
    membership_results: tuple[bool, bool, bool],
) -> InlineKeyboardMarkup:
    rows = []
    if channel1 and not membership_results[0]:
        rows.append([
            InlineKeyboardButton(
                text=button_text(t(lang, "subscription_join_channel1")),
                url=channel1,
                icon_custom_emoji_id=button_icon("channel_one"),
            )
        ])
    if channel2 and not membership_results[1]:
        rows.append([
            InlineKeyboardButton(
                text=button_text(t(lang, "subscription_join_channel2")),
                url=channel2,
                icon_custom_emoji_id=button_icon("channel_two"),
            )
        ])
    if channel3 and not membership_results[2]:
        rows.append([
            InlineKeyboardButton(
                text=button_text(t(lang, "subscription_join_channel3")),
                url=channel3,
                icon_custom_emoji_id=button_icon("channel"),
            )
        ])
    rows.append([
        _btn(t(lang, "subscription_verify"), "membership:verify", icon="success", style="success")
    ])
    return _markup(rows)


def channels_kb(
    lang: str, channel1: str, channel2: str
) -> InlineKeyboardMarkup:
    rows = []
    if channel1:
        rows.append([
            InlineKeyboardButton(text="Discount Channels", url=channel1, icon_custom_emoji_id=button_icon("channel_one"))
        ])
    if channel2:
        rows.append([
            InlineKeyboardButton(text="Brocode Services", url=channel2, icon_custom_emoji_id=button_icon("channel_two"))
        ])
    rows.append([_btn(t(lang, "btn_menu"), "menu:home", icon="navigation")])
    return _markup(rows)


def menu_kb(lang: str) -> InlineKeyboardMarkup:
    """Primary customer navigation with a restrained color hierarchy."""
    return _markup([
        [
            _btn(t(lang, "btn_shop"), "menu:shop", icon="store", style="primary"),
            _btn(t(lang, "btn_cart"), "menu:cart", icon="cart", style="primary"),
        ],
        [
            _btn(t(lang, "btn_orders"), "menu:orders", icon="orders", style="primary"),
            _btn(t(lang, "btn_wallet"), "menu:wallet", icon="welcome_wallet", style="primary"),
        ],
        [
            _btn(t(lang, "btn_profile"), "menu:profile", icon="profile", style="primary"),
            _btn(t(lang, "btn_help"), "menu:help", icon="help", style="primary"),
        ],
        [
            _btn(t(lang, "btn_language"), "menu:language", icon="language", style="primary"),
            _btn(t(lang, "btn_policies"), "menu:policies", icon="document", style="primary"),
        ],
        [
            _btn(t(lang, "btn_campaigns"), "menu:campaigns", icon="featured", style="success"),
        ],
    ])
def campaigns_menu_kb(lang: str) -> InlineKeyboardMarkup:
    return _markup([
        [_btn(t(lang, "btn_discount_campaigns"), "menu:discounts", icon="rewards", style="success")],
        [_btn(t(lang, "btn_referrals"), "menu:referrals", icon="share", style="success")],
        [_btn(t(lang, "btn_milestones"), "menu:milestones", icon="rewards", style="success")],
        [_btn(t(lang, "btn_menu"), "menu:home", icon="navigation")],
    ])


def campaigns_kb(lang: str, campaigns: list[dict]) -> InlineKeyboardMarkup:
    rows = [
        [_btn(t(lang, "campaign_claim_button"), f"campaignclaim:{campaign['id']}", icon="rewards", style="success")]
        for campaign in campaigns
    ]
    rows.append([_btn(t(lang, "btn_back"), "menu:campaigns", icon="back")])
    rows.append([_btn(t(lang, "btn_menu"), "menu:home", icon="navigation")])
    return _markup(rows)


def milestones_kb(lang: str) -> InlineKeyboardMarkup:
    return _markup([
        [_btn(t(lang, "btn_back"), "menu:campaigns", icon="back")],
        [_btn(t(lang, "btn_menu"), "menu:home", icon="navigation")],
    ])


def referral_campaigns_kb(lang: str, campaigns: list[dict]) -> InlineKeyboardMarkup:
    rows = [
        [_btn(str(campaign["name"])[:45], f"refinvite:{campaign['campaign_id']}", icon="rewards")]
        for campaign in campaigns
    ]
    rows.append([_btn(t(lang, "btn_menu"), "menu:campaigns", icon="featured")])
    return _markup(rows)


def referral_link_kb(lang: str, share_url: str) -> InlineKeyboardMarkup:
    return _markup([
        [InlineKeyboardButton(
            text=button_text(t(lang, "referral_share")),
            url=share_url,
            icon_custom_emoji_id=button_icon("share"),
            style="success",
        )],
        [_btn(t(lang, "btn_back"), "menu:campaigns", icon="back")],
    ])

def back_menu_kb(lang: str) -> InlineKeyboardMarkup:
    return _markup([
        [_btn(t(lang, "btn_back"), "menu:shop", icon="back")],
        [_btn(t(lang, "btn_menu"), "menu:home", icon="navigation")],
    ])


def available_products_kb(lang: str) -> InlineKeyboardMarkup:
    return _markup([
        [_btn(t(lang, "btn_go_to_shop"), "menu:shop", icon="store")],
        [_btn(t(lang, "btn_menu"), "menu:home", icon="navigation")],
    ])



def catalogue_broadcast_kb(lang: str) -> InlineKeyboardMarkup:
    return _markup([
        [_btn("Browse Shop", "menu:shop", icon="store")],
        [_btn(t(lang, "btn_menu"), "menu:home", icon="navigation")],
    ])



def categories_kb(lang: str, categories: list[dict]) -> InlineKeyboardMarkup:
    buttons = [
        _btn(
            str(category["name"]),
            f"cat:{category['id']}",
            icon=visual_key_for_name(category["name"], default="categories"),
        )
        for category in categories
    ]
    rows = _grid(buttons, 2)
    rows.append([
        _btn(
            t(lang, "btn_available_products"),
            "shop:available",
            icon="available_products",
            style="primary",
        )
    ])
    rows.append([_btn(t(lang, "btn_menu"), "menu:home", icon="navigation")])
    return _markup(rows)



def category_kb(
    lang: str,
    detail: dict,
    main_category_name: str | None = None,
) -> InlineKeyboardMarkup:
    rows = _grid(
        [
            _btn(
                str(category["name"]),
                f"cat:{category['id']}",
                icon=visual_key_for_name(category["name"], default="categories"),
                style="primary",
            )
            for category in detail["children"]
        ],
        2,
    )
    for product in detail["products"]:
        try:
            available = Decimal(str(product.get("available_quantity") or 0))
        except InvalidOperation:
            available = Decimal(0)
        stock_label = (
            t(lang, "stock_available", quantity=str(int(available)))
            if available > 0 else t(lang, "stock_unavailable")
        )
        if product.get("pricing_mode") == "mobile_card":
            stock_label = (
                t(lang, "mobile_card_stock_available", amount=available)
                if available > 0 else t(lang, "stock_unavailable")
            )
            label = (
                f"{product['name']} \u00b7 "
                f"{t(lang, 'mobile_card_from_price')} \u00b7 {stock_label}"
            )
        elif product.get("pricing_mode") == "usdt":
            available_text = format(available, "f")
            if "." in available_text:
                available_text = available_text.rstrip("0").rstrip(".")
            stock_label = (
                t(lang, "usdt_amount_available", amount=available_text)
                if available > 0 else t(lang, "stock_unavailable")
            )
            label = (
                f"{product['name']} \u00b7 "
                f"{money(product.get('usdt_rate') or 0)} ETB/USDT \u00b7 {stock_label}"
            )
        else:
            label = f"{product['name']} \u00b7 {product_money(product['price'])} ETB \u00b7 {stock_label}"
        rows.append([
            _btn(
                label,
                f"prod:{product['id']}",
                icon=(
                    visual_key_for_name(product["name"], default="products")
                    if visual_key_for_name(product["name"], default="products") != "products"
                    else visual_key_for_name(
                        main_category_name or detail.get("name", ""),
                        default="categories",
                    )
                ),
                style="success" if available > 0 else "danger",
            )
        ])
    parent = detail.get("parent_id")
    rows.extend([
        [_btn(t(lang, "btn_back"), f"cat:{parent}" if parent else "menu:shop", icon="back")],
        [_btn(t(lang, "btn_menu"), "menu:home", icon="navigation")],
    ])
    return _markup(rows)



def product_kb(lang: str, product: dict) -> InlineKeyboardMarkup:
    rows = []
    try:
        available = Decimal(str(product.get("available_quantity") or 0))
    except InvalidOperation:
        available = Decimal(0)
    if available > 0:
        rows.append([
            _btn(t(lang, "btn_buy_myself"), f"purchase:me:{product['id']}",
                 icon="buy_myself", style="primary")
        ])
        if product.get("pricing_mode") not in {"mobile_card", "usdt"}:
            rows.append([
                _btn(t(lang, "btn_gift_product"), f"purchase:gift:{product['id']}",
                     icon="gift_product", style="success")
            ])
    rows.extend([
        [_btn(t(lang, "btn_back"), f"cat:{product['category_id']}", icon="back")],
        [_btn(t(lang, "btn_menu"), "menu:home", icon="navigation")],
    ])
    return _markup(rows)


def usdt_address_network_kb(
    lang: str, network: str
) -> InlineKeyboardMarkup:
    if network == "bep20":
        label = t(lang, "usdt_address_switch_polygon")
        target = "polygon"
    else:
        label = t(lang, "usdt_address_switch_bep20")
        target = "bep20"

    return _markup([[_btn(label, f"usdtaddr:{target}", style="primary")]])


def usdt_amount_kb(lang: str, mode: str = "usdt") -> InlineKeyboardMarkup:
    other_mode = "budget" if mode == "usdt" else "usdt"
    other_label = t(lang, "usdt_mode_budget" if other_mode == "budget" else "usdt_mode_amount")
    return _markup([
        [_btn(other_label, f"usdtmode:{other_mode}", style="primary")],
    ])


def purchase_back_kb(lang: str) -> InlineKeyboardMarkup:
    return _markup([
        [_btn(t(lang, "btn_back"), "purchase:back", icon="back")],
        [_btn(t(lang, "btn_cancel"), "flow:cancel",
              icon="warning", style="danger")],
    ])


def purchase_method_kb(
    lang: str, *, reward_applied: bool = False, allow_reward: bool = True
) -> InlineKeyboardMarkup:
    rows = [
        [_btn(t(lang, "btn_add_to_cart"), "purchase:cart",
              icon="cart", style="success")],
    ]
    if allow_reward and reward_applied:
        rows.append([
            _btn(t(lang, "btn_change_reward"), "buynowreward",
                 icon="ticket"),
            _btn(t(lang, "btn_remove_reward"), "buynowreward:remove",
                 icon="close_x", style="danger"),
        ])
    elif allow_reward:
        rows.append([
            _btn(t(lang, "btn_apply_reward"), "buynowreward",
                 icon="ticket", style="primary")
        ])
    rows.extend([
        [_btn(t(lang, "btn_buy_now"), "purchase:now",
              icon="store", style="primary")],
        [_btn(t(lang, "btn_cancel"), "flow:cancel",
              icon="warning", style="danger")],
    ])
    return _markup(rows)


def gift_recipient_kb(lang: str, recipients: list[dict]) -> InlineKeyboardMarkup:
    rows = [
        [_btn(item["label"][:35], f"gift:recipient:{item['id']}", icon="profile")]
        for item in recipients
    ]
    rows.append([
        _btn(t(lang, "btn_enter_recipient"), "gift:enter",
             icon="success", style="success")
    ])
    rows.append([
        _btn(t(lang, "btn_back"), "purchase:back", icon="back")
    ])
    rows.append([
        _btn(t(lang, "btn_cancel"), "flow:cancel",
             icon="warning", style="danger")
    ])
    return _markup(rows)


def confirm_kb(lang: str, *, add_to_cart: bool = False) -> InlineKeyboardMarkup:
    label = "btn_add_to_cart" if add_to_cart else "btn_confirm"
    return _markup([
        [_btn(t(lang, label), "confirm", icon="cart" if add_to_cart else "success", style="success")],
        [_btn(t(lang, "btn_cancel"), "flow:cancel", icon="warning", style="danger")],
    ])


def methods_kb(lang: str, order_number: str, methods: list[str]) -> InlineKeyboardMarkup:
    rows = [
        [_btn(method_label(lang, m), f"pay:{order_number}:{m}", icon=METHOD_ICONS.get(m, "payments"), style="primary")] for m in methods
    ]
    rows.append([_btn(t(lang, "btn_cancel_order"), f"cancelorder:{order_number}", icon="warning", style="danger")])
    return _markup(rows)


def pay_kb(lang: str, order_number: str) -> InlineKeyboardMarkup:
    return _markup([
        [_btn(t(lang, "btn_change_method"), f"paymethods:{order_number}", icon="payments", style="primary")],
        [_btn(t(lang, "btn_cancel_order"), f"cancelorder:{order_number}", icon="warning", style="danger")],
    ])



def wallet_kb(lang: str) -> InlineKeyboardMarkup:
    return _markup([
        [_btn(t(lang, "wallet_btn_deposit"), "wallet:deposit", icon="payments", style="success")],
        [
            _btn(t(lang, "wallet_btn_deposit_history"), "wallet:deposits", icon="receipt"),
            _btn(t(lang, "wallet_btn_transactions"), "wallet:transactions", icon="receipt"),
        ],
        [_btn(t(lang, "wallet_btn_refresh"), "wallet:refresh", icon="processing")],
        [_btn(t(lang, "btn_menu"), "menu:home", icon="navigation")],
    ])


def wallet_deposit_methods_kb(lang: str) -> InlineKeyboardMarkup:
    return _markup([
        [_btn(method_label(lang, "telebirr"), "wallet:deposit_method:telebirr", icon="telebirr")],
        [_btn(method_label(lang, "bank_transfer"), "wallet:deposit_method:bank_transfer", icon="bank_transfer")],
        [_btn(t(lang, "btn_back"), "wallet:refresh", icon="back")],
    ])


def wallet_receiving_accounts_kb(
    lang: str, method: str, accounts: list[dict]
) -> InlineKeyboardMarkup:
    rows = [
        [_btn(
            str(account.get("label") or account.get("account_name") or account.get("account_number") or method)[:50],
            f"wallet:acct:{account['id']}",
            icon="payments",
        )]
        for account in accounts
    ]
    rows.append([_btn(t(lang, "btn_back"), "wallet:deposit", icon="back")])
    return _markup(rows)


def wallet_history_kb(lang: str) -> InlineKeyboardMarkup:
    return _markup([[
        _btn(t(lang, "btn_back"), "wallet:refresh", icon="back"),
    ]])


def back_orders_kb(lang: str) -> InlineKeyboardMarkup:
    return _markup([
        [_btn(t(lang, "btn_back"), "menu:orders", icon="back")],
        [_btn(t(lang, "btn_menu"), "menu:home", icon="navigation")],
    ])



def orders_kb(
    lang: str,
    orders: list[dict],
    *,
    pending_view: bool = False,
) -> InlineKeyboardMarkup:
    rows = []
    for order in orders:
        status = order["status"]
        label = button_text(status_label(lang, status))
        rows.append([
            _btn(
                f"{order['order_number']} \u00b7 {label}",
                f"{'pendingorder' if pending_view else 'order'}:{order['order_number']}",
                icon=ORDER_STATUS_ICONS.get(status),
            )
        ])

    if not pending_view:
        rows.append([_btn(t(lang, "btn_pending"), "menu:pending", icon="pending", style="success")])
    rows.append([_btn(t(lang, "btn_menu"), "menu:home", icon="navigation")])
    return _markup(rows)



def cart_kb(
    lang: str, items: list[dict], *, reward_applied: bool = False
) -> InlineKeyboardMarkup:
    rows = []
    for item in items:
        item_id = str(item["id"])
        quantity = int(item["quantity"])
        controls = []
        if item.get("pricing_mode") == "usdt":
            controls.append(
                _btn(t(lang, "usdt_edit_amount"), f"carteditamount:{item_id}", style="primary")
            )
        elif item.get("pricing_mode") == "mobile_card":
            controls.append(
                _btn(
                    t(lang, "mobile_card_edit_amount"),
                    f"carteditamount:{item_id}",
                    style="primary",
                )
            )
        else:
            if quantity > 1:
                controls.append(_btn("\u2212", f"cartdec:{item_id}", style="primary"))
            available = item.get("available_quantity")
            if quantity < 20 and (available is None or Decimal(str(quantity)) < Decimal(str(available))):
                controls.append(_btn("+", f"cartinc:{item_id}", style="primary"))
        controls.append(
            _btn(t(lang, "btn_remove"), f"cartdel:{item_id}", icon="warning", style="danger")
        )
        rows.append(controls)
    if items:
        allow_reward = not any(item.get("pricing_mode") == "usdt" for item in items)
        if allow_reward and reward_applied:
            rows.append([
                _btn(t(lang, "btn_change_reward"), "cartreward", icon="processing", style="primary"),
                _btn(t(lang, "btn_remove_reward"), "cartreward:remove", icon="close_x", style="danger"),
            ])
        elif allow_reward:
            rows.append([
                _btn(t(lang, "btn_apply_reward"), "cartreward", icon="ticket", style="primary")
            ])
        rows.append([
            _btn(t(lang, "btn_checkout"), "cartcheckout", icon="success", style="success")
        ])
    rows.append([
        _btn(t(lang, "btn_continue_shopping"), "menu:shop", icon="store", style="primary")
    ])
    return _markup(rows)


def cart_added_kb(lang: str) -> InlineKeyboardMarkup:
    return _markup([
        [_btn(t(lang, "btn_view_cart"), "cartview", icon="cart", style="success")],
        [_btn(t(lang, "btn_continue_shopping"), "menu:shop", icon="store", style="primary")],
    ])


def order_actions_kb(
    lang: str, order: dict, *, pending_view: bool = False
) -> InlineKeyboardMarkup:
    rows = []
    if order["status"] == "pending_payment":
        rows.append([_btn(t(lang, "btn_pay"), f"paymethods:{order['order_number']}", icon="payments", style="primary")])
        rows.append([_btn(t(lang, "btn_cancel_order"), f"cancelorder:{order['order_number']}", icon="warning", style="danger")])
    back_target = "menu:pending" if pending_view else "menu:orders"
    rows.append([_btn(t(lang, "btn_back"), back_target, icon="back")])
    return _markup(rows)


def _contact_url(contact: str) -> str | None:
    contact = (contact or "").strip()
    if contact.startswith("@") and len(contact) > 1:
        return f"https://t.me/{contact[1:]}"
    return contact if contact.startswith("http") else None



def help_kb(lang: str, links: dict[str, str]) -> InlineKeyboardMarkup:
    rows = []
    if links.get("reviews"):
        rows.append([
            InlineKeyboardButton(
                text=button_text(t(lang, "btn_reviews")),
                url=links["reviews"],
                icon_custom_emoji_id=button_icon("stars"),
            )
        ])
    rows.extend([
        [_btn(t(lang, "btn_policies"), "menu:policies", icon="document", style="success")],
        [_btn(t(lang, "btn_support"), "menu:support", icon="support", style="primary")],
        [_btn(t(lang, "btn_menu"), "menu:home", icon="navigation")],
    ])
    return _markup(rows)


def policies_kb(lang: str) -> InlineKeyboardMarkup:
    return _markup([
        [_btn(t(lang, "btn_back"), "menu:help", icon="back")],
        [_btn(t(lang, "btn_menu"), "menu:home", icon="navigation")],
    ])




def customer_phone_kb(lang: str) -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=t(lang, "btn_share_phone"), request_contact=True)],
            [KeyboardButton(text=t(lang, "btn_skip_phone"))],
        ],
        resize_keyboard=True,
        one_time_keyboard=True,
    )


def profile_kb(lang: str) -> InlineKeyboardMarkup:
    return _markup([
        [_btn(t(lang, "btn_update_phone"), "profile:phone", icon="phone")],
        [_btn(t(lang, "btn_crypto_addresses"), "profile:crypto", icon="link")],
        [_btn(t(lang, "btn_my_recipients"), "menu:recipients", icon="profile")],
        [_btn(t(lang, "btn_change_language"), "menu:language", icon="language")],
        [_btn(t(lang, "btn_my_rewards"), "menu:rewards", icon="featured", style="success")],
        [_btn(t(lang, "btn_menu"), "menu:home", icon="navigation")],
    ])


def crypto_addresses_kb(lang: str) -> InlineKeyboardMarkup:
    return _markup([
        [_btn(t(lang, "btn_edit_bep20"), "profile:crypto:bep20", icon="bep20_address")],
        [_btn(t(lang, "btn_edit_polygon"), "profile:crypto:polygon", icon="polygon_address")],
        [_btn(t(lang, "btn_back"), "menu:profile", icon="back")],
        [_btn(t(lang, "btn_menu"), "menu:home", icon="navigation")],
    ])


def crypto_address_prompt_kb(lang: str) -> InlineKeyboardMarkup:
    return _markup([
        [_btn(t(lang, "crypto_address_cancel"), "profile:crypto:cancel", icon="back")],
    ])


def my_rewards_kb(lang: str) -> InlineKeyboardMarkup:
    return _markup([
        [_btn(t(lang, "btn_back"), "menu:profile", icon="back")],
        [_btn(t(lang, "btn_menu"), "menu:home", icon="navigation")],
    ])


def recipients_kb(lang: str, recipients: list[dict]) -> InlineKeyboardMarkup:
    rows = [
        [_btn(
            item["label"][:35],
            f"recipient:view:{item['id']}",
            icon="profile",
        )]
        for item in recipients
    ]
    rows.append([
        _btn(t(lang, "recipient_add"), "recipient:add", icon="success", style="success")
    ])
    rows.append([
        _btn(t(lang, "btn_back"), "menu:profile", icon="back")
    ])
    return _markup(rows)


def recipient_detail_kb(lang: str, recipient_id: str) -> InlineKeyboardMarkup:
    return _markup([
        [_btn(t(lang, "recipient_edit"), f"recipient:edit:{recipient_id}", icon="edit", style="primary")],
        [_btn(t(lang, "recipient_delete"), f"recipient:delete:{recipient_id}", icon="delete", style="danger")],
        [_btn(t(lang, "recipient_back"), "menu:recipients", icon="back")],
    ])


def recipient_delete_kb(lang: str, recipient_id: str) -> InlineKeyboardMarkup:
    return _markup([
        [_btn(t(lang, "recipient_confirm_delete"), f"recipient:confirm_delete:{recipient_id}", style="danger")],
        [_btn(t(lang, "recipient_cancel"), f"recipient:view:{recipient_id}")],
    ])



def support_kb(lang: str, contact: str) -> InlineKeyboardMarkup:
    rows = []
    url = _contact_url(contact)
    if url:
        rows.append([
            InlineKeyboardButton(
                text=button_text(t(lang, "btn_support")),
                url=url,
                icon_custom_emoji_id=button_icon("support"),
            )
        ])
    rows.extend([
        [_btn(t(lang, "btn_back"), "menu:help", icon="back")],
        [_btn(t(lang, "btn_menu"), "menu:home", icon="navigation")],
    ])
    return _markup(rows)


def admin_kb(order_number: str, status: str, customer_id: int | None = None) -> InlineKeyboardMarkup | None:
    rows = []
    if status == "paid":
        rows.append([_btn("Start processing", f"adm:proc:{order_number}", icon="processing", style="primary"), _btn("Delivered", f"adm:done:{order_number}", icon="success", style="success")])
    elif status == "processing":
        rows.append([_btn("Delivered", f"adm:done:{order_number}", icon="success", style="success")])
    if customer_id:
        rows.append([InlineKeyboardButton(text="Message customer", url=f"tg://user?id={customer_id}", icon_custom_emoji_id=button_icon("support"))])
    return _markup(rows) if rows else None
