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
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=t(lang, "btn_shop")), KeyboardButton(text=t(lang, "btn_orders"))],
            [KeyboardButton(text=t(lang, "btn_language")), KeyboardButton(text=t(lang, "btn_help"))],
        ],
        resize_keyboard=True,
        is_persistent=True,
    )


def language_kb() -> InlineKeyboardMarkup:
    return _markup([[_btn("🇬🇧 English", "lang:en"), _btn("🇪🇹 አማርኛ", "lang:am")]])


def menu_kb(lang: str) -> InlineKeyboardMarkup:
    return _markup([
        [_btn(t(lang, "btn_shop"), "menu:shop"), _btn(t(lang, "btn_orders"), "menu:orders")],
        [_btn(t(lang, "btn_language"), "menu:language"), _btn(t(lang, "btn_help"), "menu:help")],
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
        label = f"{category_icon(product['name'], '📦')} {product['name']} · {money(product['price'])} ETB"
        rows.append([_btn(label, f"prod:{product['id']}")])
    parent = detail.get("parent_id")
    rows.append([_btn(t(lang, "btn_back"), f"cat:{parent}" if parent else "menu:shop")])
    return _markup(rows)


def product_kb(lang: str, product: dict) -> InlineKeyboardMarkup:
    return _markup([
        [_btn(t(lang, "btn_order_now"), f"buy:{product['id']}")],
        [_btn(t(lang, "btn_back"), f"cat:{product['category_id']}")],
    ])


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
