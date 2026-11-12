from aiogram.types import InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from bot.texts import method_label, money, status_label, t

# Telegram limits button data to 64 bytes, so buttons carry ids, never names.


def language_kb() -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(text="English", callback_data="lang:en")
    b.button(text="አማርኛ", callback_data="lang:am")
    b.adjust(2)
    return b.as_markup()


def menu_kb(lang: str) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(text=t(lang, "btn_shop"), callback_data="menu:shop")
    b.button(text=t(lang, "btn_orders"), callback_data="menu:orders")
    b.button(text=t(lang, "btn_language"), callback_data="menu:language")
    b.button(text=t(lang, "btn_help"), callback_data="menu:help")
    b.adjust(2)
    return b.as_markup()


def back_menu_kb(lang: str) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(text=t(lang, "btn_menu"), callback_data="menu:home")
    return b.as_markup()


def categories_kb(lang: str, categories: list[dict]) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    for category in categories:
        b.button(text=f"📁 {category['name']}", callback_data=f"cat:{category['id']}")
    b.button(text=t(lang, "btn_menu"), callback_data="menu:home")
    b.adjust(1)
    return b.as_markup()


def category_kb(lang: str, detail: dict) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    for child in detail["children"]:
        b.button(text=f"📁 {child['name']}", callback_data=f"cat:{child['id']}")
    for product in detail["products"]:
        b.button(text=f"{product['name']} — {money(product['price'])} ETB", callback_data=f"prod:{product['id']}")
    parent = detail.get("parent_id")
    b.button(text=t(lang, "btn_back"), callback_data=f"cat:{parent}" if parent else "menu:shop")
    b.adjust(1)
    return b.as_markup()


def product_kb(lang: str, product: dict) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(text=t(lang, "btn_order_now"), callback_data=f"buy:{product['id']}")
    b.button(text=t(lang, "btn_back"), callback_data=f"cat:{product['category_id']}")
    b.adjust(1)
    return b.as_markup()


def confirm_kb(lang: str) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(text=t(lang, "btn_confirm"), callback_data="confirm")
    b.button(text=t(lang, "btn_cancel"), callback_data="flow:cancel")
    b.adjust(1)
    return b.as_markup()


def methods_kb(lang: str, order_number: str, methods: list[str]) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    for method in methods:
        b.button(text=f"💳 {method_label(lang, method)}", callback_data=f"pay:{order_number}:{method}")
    b.button(text=t(lang, "btn_cancel_order"), callback_data=f"cancelorder:{order_number}")
    b.adjust(1)
    return b.as_markup()


def pay_kb(lang: str, order_number: str) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(text=t(lang, "btn_change_method"), callback_data=f"paymethods:{order_number}")
    b.button(text=t(lang, "btn_cancel_order"), callback_data=f"cancelorder:{order_number}")
    b.adjust(1)
    return b.as_markup()


def orders_kb(lang: str, orders: list[dict]) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    for order in orders:
        b.button(
            text=f"{order['order_number']} · {status_label(lang, order['status'])}",
            callback_data=f"order:{order['order_number']}",
        )
    b.button(text=t(lang, "btn_menu"), callback_data="menu:home")
    b.adjust(1)
    return b.as_markup()


def order_actions_kb(lang: str, order: dict) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    if order["status"] == "pending_payment":
        b.button(text=t(lang, "btn_pay"), callback_data=f"paymethods:{order['order_number']}")
        b.button(text=t(lang, "btn_cancel_order"), callback_data=f"cancelorder:{order['order_number']}")
    b.button(text=t(lang, "btn_back"), callback_data="menu:orders")
    b.adjust(1)
    return b.as_markup()
