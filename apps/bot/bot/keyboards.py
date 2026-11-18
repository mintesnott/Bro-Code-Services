from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton, ReplyKeyboardMarkup

from bot.texts import category_icon, method_label, money, status_label, t

# Telegram limits button data to 64 bytes, so buttons carry ids, never names.

METHOD_ICONS = {"telebirr": "📱", "cbe_birr": "💳", "bank_transfer": "🏦"}


def _btn(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=data)


def _grid(buttons: list[InlineKeyboardButton], per_row: int) -> list[list[InlineKeyboardButton]]:
    return [buttons[i:i + per_row] for i in range(0, len(buttons), per_row)]


def _markup(rows: list[list[InlineKeyboardButton]]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=rows)


def main_reply_kb(lang: str) -> ReplyKeyboardMarkup:
    """The permanent button bar at the bottom of the chat."""
    def row(a: str, b: str) -> list[KeyboardButton]:
        return [KeyboardButton(text=t(lang, a)), KeyboardButton(text=t(lang, b))]

    return ReplyKeyboardMarkup(
        keyboard=[
            row("btn_shop", "btn_orders"),
            row("btn_pending", "btn_profile"),
            row("btn_support", "btn_help"),
            row("btn_language", "btn_policies"),
            [KeyboardButton(text=t(lang, "btn_campaigns"))],
            [KeyboardButton(text=t(lang, "btn_referrals"))],
        ],
        resize_keyboard=True,
        is_persistent=True,
    )


def language_kb() -> InlineKeyboardMarkup:
    return _markup([[_btn("🇬🇧 English", "lang:en"), _btn("🇪🇹 አማርኛ", "lang:am")]])


def menu_kb(lang: str) -> InlineKeyboardMarkup:
    return _markup([
        [_btn(t(lang, "btn_shop"), "menu:shop"), _btn(t(lang, "btn_orders"), "menu:orders")],
        [_btn(t(lang, "btn_pending"), "menu:pending"), _btn(t(lang, "btn_profile"), "menu:profile")],
        [_btn(t(lang, "btn_support"), "menu:support"), _btn(t(lang, "btn_help"), "menu:help")],
        [_btn(t(lang, "btn_campaigns"), "menu:campaigns")],
        [_btn(t(lang, "btn_referrals"), "menu:referrals")],
    ])



def campaigns_kb(lang: str, campaigns: list[dict]) -> InlineKeyboardMarkup:
    rows = [
        [_btn(t(lang, "campaign_claim_button"), f"campaignclaim:{campaign['id']}")]
        for campaign in campaigns
    ]
    rows.append([_btn(t(lang, "btn_menu"), "menu:home")])
    return _markup(rows)


def referral_campaigns_kb(lang: str, campaigns: list[dict]) -> InlineKeyboardMarkup:
    rows = [
        [_btn(f"🎁 {str(campaign['name'])[:45]}", f"refinvite:{campaign['campaign_id']}")]
        for campaign in campaigns
    ]
    rows.append([_btn(t(lang, "btn_menu"), "menu:home")])
    return _markup(rows)


def referral_link_kb(lang: str, url: str) -> InlineKeyboardMarkup:
    return _markup([
        [InlineKeyboardButton(text=t(lang, "referral_invite"), url=url)],
        [_btn(t(lang, "btn_back"), "menu:referrals")],
    ])

def back_menu_kb(lang: str) -> InlineKeyboardMarkup:
    return _markup([[_btn(t(lang, "btn_menu"), "menu:home")]])


def categories_kb(lang: str, categories: list[dict]) -> InlineKeyboardMarkup:
    buttons = [_btn(f"{category_icon(c['name'], '📁')} {c['name']}", f"cat:{c['id']}") for c in categories]
    return _markup(_grid(buttons, 2) + [[_btn(t(lang, "btn_menu"), "menu:home")]])


def category_kb(lang: str, detail: dict) -> InlineKeyboardMarkup:
    rows = _grid(
        [_btn(f"{category_icon(c['name'], '📁')} {c['name']}", f"cat:{c['id']}") for c in detail["children"]], 2
    )
    for product in detail["products"]:
        available = int(product.get("available_quantity", 0))
        stock_label = (
            t(lang, "stock_available", quantity=available)
            if available > 0 else t(lang, "stock_unavailable")
        )
        label = f"{category_icon(product['name'], '📦')} {product['name']} · {money(product['price'])} ETB · {stock_label}"
        rows.append([_btn(label, f"prod:{product['id']}")])
    parent = detail.get("parent_id")
    rows.append([_btn(t(lang, "btn_back"), f"cat:{parent}" if parent else "menu:shop")])
    return _markup(rows)


def product_kb(lang: str, product: dict) -> InlineKeyboardMarkup:
    rows = []
    if int(product.get("available_quantity", 0)) > 0:
        rows.append([_btn(t(lang, "btn_order_now"), f"buy:{product['id']}")])
    rows.append([_btn(t(lang, "btn_back"), f"cat:{product['category_id']}")])
    return _markup(rows)


def confirm_kb(lang: str) -> InlineKeyboardMarkup:
    return _markup([[_btn(t(lang, "btn_confirm"), "confirm")], [_btn(t(lang, "btn_cancel"), "flow:cancel")]])


def methods_kb(lang: str, order_number: str, methods: list[str]) -> InlineKeyboardMarkup:
    rows = [
        [_btn(f"{METHOD_ICONS.get(m, '💳')} {method_label(lang, m)}", f"pay:{order_number}:{m}")] for m in methods
    ]
    rows.append([_btn(t(lang, "btn_cancel_order"), f"cancelorder:{order_number}")])
    return _markup(rows)


def pay_kb(lang: str, order_number: str) -> InlineKeyboardMarkup:
    return _markup([
        [_btn(t(lang, "btn_change_method"), f"paymethods:{order_number}")],
        [_btn(t(lang, "btn_cancel_order"), f"cancelorder:{order_number}")],
    ])


def orders_kb(lang: str, orders: list[dict]) -> InlineKeyboardMarkup:
    rows = [
        [_btn(f"{o['order_number']} · {status_label(lang, o['status'])}", f"order:{o['order_number']}")]
        for o in orders
    ]
    rows.append([_btn(t(lang, "btn_menu"), "menu:home")])
    return _markup(rows)


def order_actions_kb(lang: str, order: dict) -> InlineKeyboardMarkup:
    rows = []
    if order["status"] == "pending_payment":
        rows.append([_btn(t(lang, "btn_pay"), f"paymethods:{order['order_number']}")])
        rows.append([_btn(t(lang, "btn_cancel_order"), f"cancelorder:{order['order_number']}")])
    rows.append([_btn(t(lang, "btn_back"), "menu:orders")])
    return _markup(rows)


def _contact_url(contact: str) -> str | None:
    contact = (contact or "").strip()
    if contact.startswith("@") and len(contact) > 1:
        return f"https://t.me/{contact[1:]}"
    return contact if contact.startswith("http") else None


def help_kb(lang: str, links: dict[str, str]) -> InlineKeyboardMarkup | None:
    # Help only contains external information links, not another main menu.
    link_buttons = [
        InlineKeyboardButton(text=t(lang, key), url=links[name])
        for name, key in (("channel", "btn_channel"), ("reviews", "btn_reviews"), ("logs", "btn_logs"))
        if links.get(name)
    ]
    return _markup(_grid(link_buttons, 2)) if link_buttons else None


def profile_kb(lang: str) -> InlineKeyboardMarkup:
    return _markup([[_btn(t(lang, "btn_change_language"), "menu:language")], [_btn(t(lang, "btn_menu"), "menu:home")]])


def support_kb(lang: str, contact: str) -> InlineKeyboardMarkup | None:
    # Support has only its direct contact link. Other destinations use Telegram's Menu.
    url = _contact_url(contact)
    if not url:
        return None
    return _markup([[InlineKeyboardButton(text=t(lang, "btn_support"), url=url)]])


def admin_kb(order_number: str, status: str, customer_id: int | None = None) -> InlineKeyboardMarkup | None:
    rows = []
    if status == "paid":
        rows.append([_btn("🛠 Start processing", f"adm:proc:{order_number}"), _btn("✅ Delivered", f"adm:done:{order_number}")])
    elif status == "processing":
        rows.append([_btn("✅ Delivered", f"adm:done:{order_number}")])
    if customer_id:
        rows.append([InlineKeyboardButton(text="💬 Message customer", url=f"tg://user?id={customer_id}")])
    return _markup(rows) if rows else None
