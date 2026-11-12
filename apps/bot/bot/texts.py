"""Every user-facing text, in English and Amharic. No Telegram imports, so it is easy to test.

Amharic wording should be read once by a native speaker before launch.
"""
from __future__ import annotations

import html
from decimal import Decimal, InvalidOperation

SEP = "➿" * 13
LANGS = ("en", "am")

TEXTS: dict[str, dict[str, str]] = {
    "en": {
        "choose_language": "🌐 Please choose your language\nቋንቋ ይምረጡ",
        "welcome": "👋 Welcome to <b>Bro Code 5G</b>!\nBuy Telegram Premium, subscriptions and data packages — fast and automatic.",
        "menu_title": "What would you like to do?",
        "btn_shop": "🛍 Shop",
        "btn_orders": "📦 My orders",
        "btn_language": "🌐 Language",
        "btn_help": "❓ Help",
        "btn_back": "⬅️ Back",
        "btn_menu": "🏠 Menu",
        "btn_order_now": "🛒 Order now",
        "btn_confirm": "✅ Confirm order",
        "btn_cancel": "❌ Cancel",
        "btn_cancel_order": "❌ Cancel order",
        "btn_pay": "💳 Pay now",
        "btn_change_method": "🔄 Change payment method",
        "shop_title": "🛍 <b>Shop</b>\nChoose a category:",
        "shop_empty": "The shop is empty right now. Please check back soon.",
        "category_title": "📁 <b>{name}</b>\n{description}",
        "category_empty": "Nothing here yet.",
        "product_card": "📦 <b>{name}</b>\n{description}\n💵 Price: <b>{price} ETB</b>",
        "ask_field": "✍️ Please send: <b>{label}</b>",
        "ask_field_optional": "✍️ Please send: <b>{label}</b>\n(optional — send - to skip)",
        "field_invalid": "That doesn't look right. Please try again.",
        "confirm_order": "🧾 <b>Please confirm your order</b>\n📦 {name}\n💵 {price} ETB{details}",
        "order_created": "✅ Order <b>{order}</b> created.\nNow choose how you want to pay:",
        "no_methods": "😕 Payment is temporarily unavailable. Please try again later.",
        "choose_method": "💳 Choose your payment method for order <b>{order}</b>:",
        "send_text": "📝 Please send the SMS text (or the transaction number) as a message, not a picture.",
        "session_expired": "That session has expired. Please start again from the menu.",
        "pay_title": "💵  Payment — {method} 🏦",
        "pay_order": "😀 Order: {order}",
        "pay_item": "📦 Item: {item}",
        "pay_amount": "💵 Amount: {amount} ETB",
        "pay_send": "📤 Send exactly {amount} ETB to:",
        "pay_name": "👤 Account name: {name}",
        "pay_steps": "😀 Steps:",
        "pay_step_open": "🌌 Open {app} 🏦",
        "pay_step_send": "🌌 Send {amount} ETB to the {target} above. 📤",
        "pay_step_paste": "🌌 After you pay, paste the SMS you get from the bank ({providers}). 📝",
        "pay_important": "⚠️ Important:",
        "pay_rule_exact": "➖ Send the exact amount — a different amount needs manual review.",
        "pay_rule_once": "➖ Each transaction number can be used once.",
        "pay_rule_auto": "➖ Verification is automatic and usually instant.",
        "pay_rule_manual": "➖ Payments above {cap} ETB are verified by our team, which can take a little longer.",
        "pay_rule_hold": "➖ This order is held for {minutes} minutes.",
        "pay_tip": "📰 Tip: right after paying, paste the whole SMS (or just the transaction number) for the fastest verification. ⚡️",
        "proof_verified": "✅ <b>Payment verified!</b>\nOrder <b>{order}</b> is paid. We're preparing your item.",
        "proof_pending": "📨 Got it! We're waiting for the bank's confirmation SMS — this usually takes a few seconds. I'll message you here as soon as it's verified.",
        "proof_review": "⏳ Thanks! Your payment details are being checked by our team. This can take a little longer. I'll message you here with the result.",
        "proof_not_found": "🤔 I couldn't find a transaction number in that message.\nPlease paste the <b>whole SMS</b> you received from the bank, or send just the transaction number.",
        "bank_ask_account": "🏦 Please send the <b>last 4 digits of the CBE account</b> you paid from.",
        "bank_ask_name": "👤 Now send the <b>name on that account</b> (as it appears in CBE).",
        "bank_bad_account": "Please send at least 4 digits.",
        "claim_conflict": "⚠️ {detail}",
        "order_not_payable": "This order can no longer accept a payment ({status}).",
        "orders_title": "📦 <b>My orders</b>",
        "orders_empty": "You have no orders yet.",
        "order_detail": "🧾 <b>Order {order}</b>\n📦 {items}\n💵 {total} ETB\n📌 Status: <b>{status}</b>",
        "order_cancelled": "❌ Order {order} was cancelled.",
        "error_generic": "😕 Something went wrong. Please try again in a moment.",
        "error_unreachable": "🔌 I can't reach the shop system right now. Please try again shortly.",
        "flow_cancelled": "Cancelled.",
        "help": "❓ <b>Help</b>\n1️⃣ Tap Shop and pick a product.\n2️⃣ Confirm your order.\n3️⃣ Pay using the instructions.\n4️⃣ Paste the bank SMS here — we verify it automatically.\n\n{support}",
        "support_line": "Need a person? Contact {contact}.",
        "support_none": "Need a person? Please contact support.",
        "n_paid": "✅ <b>Payment verified!</b> Order <b>{order}</b> is paid. We're preparing your item.",
        "n_review": "⏳ Order <b>{order}</b>: your payment is being checked by our team. This can take a little longer.",
        "n_rejected": "❌ Order <b>{order}</b>: we couldn't verify your payment. Please send the correct transaction number, or contact support.",
        "n_processing": "🛠 Order <b>{order}</b> is being processed.",
        "n_completed": "🎉 Order <b>{order}</b> is complete. Thank you for choosing Bro Code 5G!",
        "n_cancelled": "❌ Order <b>{order}</b> was cancelled.",
        "n_expired": "⌛ Order <b>{order}</b> expired because no payment arrived in time. You can place a new order any time.",
        "n_refunded": "↩️ Order <b>{order}</b> was refunded.",
        "status_pending_payment": "Waiting for payment",
        "status_payment_submitted": "Checking payment",
        "status_paid": "Paid ✅",
        "status_processing": "Processing 🛠",
        "status_completed": "Completed 🎉",
        "status_cancelled": "Cancelled",
        "status_expired": "Expired",
        "status_refunded": "Refunded",
    },
    "am": {
        "choose_language": "🌐 Please choose your language\nቋንቋ ይምረጡ",
        "welcome": "👋 እንኳን ወደ <b>Bro Code 5G</b> በደህና መጡ!\nቴሌግራም ፕሪሚየም፣ የተለያዩ ደንበኝነቶችና የዳታ ፓኬጆችን በፍጥነት እና በራስ-ሰር ይግዙ።",
        "menu_title": "ምን ማድረግ ይፈልጋሉ?",
        "btn_shop": "🛍 ሱቅ",
        "btn_orders": "📦 ትዕዛዞቼ",
        "btn_language": "🌐 ቋንቋ",
        "btn_help": "❓ እገዛ",
        "btn_back": "⬅️ ተመለስ",
        "btn_menu": "🏠 ዋና ዝርዝር",
        "btn_order_now": "🛒 አሁን እዘዝ",
        "btn_confirm": "✅ ትዕዛዙን አረጋግጥ",
        "btn_cancel": "❌ ሰርዝ",
        "btn_cancel_order": "❌ ትዕዛዙን ሰርዝ",
        "btn_pay": "💳 አሁን ክፈል",
        "btn_change_method": "🔄 የክፍያ መንገድ ቀይር",
        "shop_title": "🛍 <b>ሱቅ</b>\nምድብ ይምረጡ:",
        "shop_empty": "ሱቁ አሁን ባዶ ነው። እባክዎ ቆይተው ይመለሱ።",
        "category_title": "📁 <b>{name}</b>\n{description}",
        "category_empty": "እዚህ ገና ምንም የለም።",
        "product_card": "📦 <b>{name}</b>\n{description}\n💵 ዋጋ: <b>{price} ብር</b>",
        "ask_field": "✍️ እባክዎ ይላኩ: <b>{label}</b>",
        "ask_field_optional": "✍️ እባክዎ ይላኩ: <b>{label}</b>\n(አማራጭ — ለመዝለል - ይላኩ)",
        "field_invalid": "ይህ ትክክል አይመስልም። እባክዎ እንደገና ይሞክሩ።",
        "confirm_order": "🧾 <b>እባክዎ ትዕዛዝዎን ያረጋግጡ</b>\n📦 {name}\n💵 {price} ብር{details}",
        "order_created": "✅ ትዕዛዝ <b>{order}</b> ተፈጥሯል።\nአሁን የሚከፍሉበትን መንገድ ይምረጡ:",
        "no_methods": "😕 ክፍያ ለጊዜው አይገኝም። እባክዎ ቆይተው ይሞክሩ።",
        "choose_method": "💳 ለትዕዛዝ <b>{order}</b> የክፍያ መንገድ ይምረጡ:",
        "send_text": "📝 እባክዎ የSMS ጽሑፉን (ወይም የግብይት ቁጥሩን) በመልእክት ይላኩ፣ በምስል አይደለም።",
        "session_expired": "ይህ ክፍለ ጊዜ አልፏል። እባክዎ ከዋናው ዝርዝር እንደገና ይጀምሩ።",
        "pay_title": "💵  ክፍያ — {method} 🏦",
        "pay_order": "😀 ትዕዛዝ: {order}",
        "pay_item": "📦 እቃ: {item}",
        "pay_amount": "💵 መጠን: {amount} ብር",
        "pay_send": "📤 በትክክል {amount} ብር ወደዚህ ይላኩ:",
        "pay_name": "👤 የመለያ ስም: {name}",
        "pay_steps": "😀 ደረጃዎች:",
        "pay_step_open": "🌌 {app} ይክፈቱ 🏦",
        "pay_step_send": "🌌 {amount} ብር ከላይ ወዳለው {target} ይላኩ። 📤",
        "pay_step_paste": "🌌 ከከፈሉ በኋላ ከባንኩ ({providers}) የደረሰዎትን SMS እዚህ ይለጥፉ። 📝",
        "pay_important": "⚠️ አስፈላጊ:",
        "pay_rule_exact": "➖ ትክክለኛውን መጠን ይላኩ — የተለየ መጠን በሰው ማረጋገጫ ይታያል።",
        "pay_rule_once": "➖ እያንዳንዱ የግብይት ቁጥር አንድ ጊዜ ብቻ መጠቀም ይቻላል።",
        "pay_rule_auto": "➖ ማረጋገጫው በራስ-ሰር ሲሆን ብዙውን ጊዜ ወዲያውኑ ነው።",
        "pay_rule_manual": "➖ ከ{cap} ብር በላይ ክፍያዎች በቡድናችን ይረጋገጣሉ፤ ትንሽ ሊዘገይ ይችላል።",
        "pay_rule_hold": "➖ ይህ ትዕዛዝ ለ{minutes} ደቂቃ ይቆያል።",
        "pay_tip": "📰 ጠቃሚ ምክር: ከከፈሉ በኋላ ወዲያውኑ ሙሉውን SMS (ወይም የግብይት ቁጥሩን ብቻ) ይለጥፉ — ፈጣን ማረጋገጫ ያገኛሉ። ⚡️",
        "proof_verified": "✅ <b>ክፍያዎ ተረጋግጧል!</b>\nትዕዛዝ <b>{order}</b> ተከፍሏል። እቃዎን እያዘጋጀን ነው።",
        "proof_pending": "📨 ተቀብያለሁ! የባንኩን የማረጋገጫ SMS እየጠበቅን ነው — ብዙውን ጊዜ ጥቂት ሰከንዶች ይወስዳል። ሲረጋገጥ እዚሁ እነግርዎታለሁ።",
        "proof_review": "⏳ አመሰግናለሁ! የክፍያ መረጃዎ በቡድናችን እየታየ ነው። ትንሽ ሊዘገይ ይችላል። ውጤቱን እዚሁ እነግርዎታለሁ።",
        "proof_not_found": "🤔 በዚህ መልእክት ውስጥ የግብይት ቁጥር አላገኘሁም።\nእባክዎ ከባንኩ የደረሰዎትን <b>ሙሉ SMS</b> ይለጥፉ፣ ወይም የግብይት ቁጥሩን ብቻ ይላኩ።",
        "bank_ask_account": "🏦 እባክዎ የከፈሉበትን <b>የCBE አካውንት የመጨረሻ 4 አሃዞች</b> ይላኩ።",
        "bank_ask_name": "👤 አሁን በዚያ አካውንት ላይ ያለውን <b>ስም</b> ይላኩ (በCBE እንደሚታየው)።",
        "bank_bad_account": "እባክዎ ቢያንስ 4 አሃዞች ይላኩ።",
        "claim_conflict": "⚠️ {detail}",
        "order_not_payable": "ይህ ትዕዛዝ ክፍያ መቀበል አይችልም ({status})።",
        "orders_title": "📦 <b>ትዕዛዞቼ</b>",
        "orders_empty": "እስካሁን ምንም ትዕዛዝ የለዎትም።",
        "order_detail": "🧾 <b>ትዕዛዝ {order}</b>\n📦 {items}\n💵 {total} ብር\n📌 ሁኔታ: <b>{status}</b>",
        "order_cancelled": "❌ ትዕዛዝ {order} ተሰርዟል።",
        "error_generic": "😕 የሆነ ችግር ተፈጥሯል። እባክዎ ከጥቂት ጊዜ በኋላ ይሞክሩ።",
        "error_unreachable": "🔌 አሁን ከሱቅ ስርዓቱ ጋር መገናኘት አልቻልኩም። እባክዎ ትንሽ ቆይተው ይሞክሩ።",
        "flow_cancelled": "ተሰርዟል።",
        "help": "❓ <b>እገዛ</b>\n1️⃣ «ሱቅ» ን ተጭነው ምርት ይምረጡ።\n2️⃣ ትዕዛዝዎን ያረጋግጡ።\n3️⃣ በተሰጠው መመሪያ መሰረት ይክፈሉ።\n4️⃣ የባንኩን SMS እዚህ ይለጥፉ — በራስ-ሰር እናረጋግጣለን።\n\n{support}",
        "support_line": "ሰው ያስፈልግዎታል? {contact} ን ያግኙ።",
        "support_none": "ሰው ያስፈልግዎታል? እባክዎ ድጋፍ ሰጪውን ያግኙ።",
        "n_paid": "✅ <b>ክፍያዎ ተረጋግጧል!</b> ትዕዛዝ <b>{order}</b> ተከፍሏል። እቃዎን እያዘጋጀን ነው።",
        "n_review": "⏳ ትዕዛዝ <b>{order}</b>: ክፍያዎ በቡድናችን እየታየ ነው። ትንሽ ሊዘገይ ይችላል።",
        "n_rejected": "❌ ትዕዛዝ <b>{order}</b>: ክፍያዎን ማረጋገጥ አልቻልንም። እባክዎ ትክክለኛውን የግብይት ቁጥር ይላኩ፣ ወይም ድጋፍ ሰጪውን ያግኙ።",
        "n_processing": "🛠 ትዕዛዝ <b>{order}</b> በሂደት ላይ ነው።",
        "n_completed": "🎉 ትዕዛዝ <b>{order}</b> ተጠናቋል። Bro Code 5G ን ስለመረጡ እናመሰግናለን!",
        "n_cancelled": "❌ ትዕዛዝ <b>{order}</b> ተሰርዟል።",
        "n_expired": "⌛ ትዕዛዝ <b>{order}</b> ክፍያ በጊዜው ስላልደረሰ ጊዜው አልፏል። በማንኛውም ጊዜ አዲስ ትዕዛዝ ማዘዝ ይችላሉ።",
        "n_refunded": "↩️ ትዕዛዝ <b>{order}</b> ተመላሽ ተደርጓል።",
        "status_pending_payment": "ክፍያ በመጠበቅ ላይ",
        "status_payment_submitted": "ክፍያ በማረጋገጥ ላይ",
        "status_paid": "ተከፍሏል ✅",
        "status_processing": "በሂደት ላይ 🛠",
        "status_completed": "ተጠናቋል 🎉",
        "status_cancelled": "ተሰርዟል",
        "status_expired": "ጊዜው አልፏል",
        "status_refunded": "ተመላሽ ተደርጓል",
    },
}

# Per payment method: display name, label of the account number, app to open, who gets the SMS.
METHODS: dict[str, dict[str, dict[str, str]]] = {
    "en": {
        "telebirr": {"name": "Telebirr", "number": "Telebirr number", "app": "the Telebirr app", "target": "number", "providers": "Telebirr"},
        "cbe_birr": {"name": "CBE Birr", "number": "CBE Birr number", "app": "the CBE Birr app", "target": "number", "providers": "CBE Birr"},
        "bank_transfer": {"name": "CBE Bank", "number": "CBE account number", "app": "the CBE mobile banking app", "target": "account", "providers": "CBE"},
    },
    "am": {
        "telebirr": {"name": "ቴሌብር", "number": "የቴሌብር ቁጥር", "app": "የቴሌብር መተግበሪያ", "target": "ቁጥር", "providers": "ቴሌብር"},
        "cbe_birr": {"name": "CBE ብር", "number": "የCBE ብር ቁጥር", "app": "የCBE ብር መተግበሪያ", "target": "ቁጥር", "providers": "CBE ብር"},
        "bank_transfer": {"name": "CBE ባንክ", "number": "የCBE አካውንት ቁጥር", "app": "የCBE ሞባይል ባንኪንግ መተግበሪያ", "target": "አካውንት", "providers": "CBE"},
    },
}


def esc(value) -> str:
    """HTML-escape anything that came from a user or from the admin's catalog."""
    return html.escape("" if value is None else str(value))


def t(lang: str, key: str, **kwargs) -> str:
    table = TEXTS.get(lang) or TEXTS["en"]
    template = table[key]
    return template.format(**kwargs) if kwargs else template


def money(value) -> str:
    try:
        return f"{Decimal(str(value)):.2f}"
    except InvalidOperation:
        return str(value)


def _method(lang: str, method: str) -> dict[str, str]:
    table = METHODS.get(lang) or METHODS["en"]
    return table.get(method) or {"name": method, "number": "Number", "app": method, "target": "number", "providers": method}


def method_label(lang: str, method: str) -> str:
    return _method(lang, method)["name"]


def status_label(lang: str, status: str) -> str:
    table = TEXTS.get(lang) or TEXTS["en"]
    return table.get(f"status_{status}", status)


def order_items_text(order: dict) -> str:
    parts = []
    for item in order.get("items", []):
        qty = item.get("quantity", 1)
        parts.append(item["product_name"] if qty == 1 else f"{item['product_name']} × {qty}")
    return ", ".join(parts)


def instruction_text(
    lang: str,
    *,
    order_number: str,
    item: str,
    amount,
    method: str,
    accounts: list[dict],
    cap,
    hold_minutes: int,
) -> str:
    """The payment screen, following the shop owner's layout."""
    names = _method(lang, method)
    amount_text = money(amount)
    lines = [
        t(lang, "pay_title", method=names["name"]),
        t(lang, "pay_order", order=esc(order_number)),
        t(lang, "pay_item", item=esc(item)),
        t(lang, "pay_amount", amount=amount_text),
        "",
        SEP,
        t(lang, "pay_send", amount=amount_text),
    ]
    for index, account in enumerate(accounts):
        if index:
            lines.append("")
        lines.append(f"🏦 {names['number']}: <code>{esc(account['account_number'])}</code>")
        lines.append(t(lang, "pay_name", name=esc(account["account_name"])))
        if account.get("instructions"):
            lines.append(esc(account["instructions"]))
    lines += [
        SEP,
        "",
        t(lang, "pay_steps"),
        "",
        t(lang, "pay_step_open", app=names["app"]),
        t(lang, "pay_step_send", amount=amount_text, target=names["target"]),
        t(lang, "pay_step_paste", providers=names["providers"]),
        "",
        t(lang, "pay_important"),
        t(lang, "pay_rule_exact"),
        t(lang, "pay_rule_once"),
    ]
    if Decimal(str(amount)) > Decimal(str(cap)):
        lines.append(t(lang, "pay_rule_manual", cap=money(cap)))
    else:
        lines.append(t(lang, "pay_rule_auto"))
    lines += [t(lang, "pay_rule_hold", minutes=hold_minutes), "", t(lang, "pay_tip")]
    return "\n".join(lines)
