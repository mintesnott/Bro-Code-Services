"""Every user-facing text, in English and Amharic. No Telegram imports, so it is easy to test.

Edit the wording here: one file controls how the whole bot reads and looks.
Amharic wording should be read once by a native speaker before launch.
"""
from __future__ import annotations

import html
from decimal import Decimal, InvalidOperation

HEADER = "━━━━━━━━━━━━━━"
LANGS = ("en", "am")

TEXTS: dict[str, dict[str, str]] = {
    "en": {
        "choose_language": "🌐 Please choose your language\nቋንቋ ይምረጡ",
        "welcome": "✨ <b>Bro Code 5G</b>\n<i>Premium subscriptions & data bundles — delivered fast.</i>\n\n⚡ Fast verification\n🔒 Safe local payments\n🕒 Always open\n\nTap a button below to begin 👇",
        "menu_title": "👇 What would you like to do?",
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
        "shop_title": "🛍 <b>Shop</b>\n━━━━━━━━━━━━━━\nPick a category 👇",
        "shop_empty": "The shop is empty right now. Please check back soon.",
        "category_title": "{icon} <b>{name}</b>\n━━━━━━━━━━━━━━\n{description}",
        "category_empty": "Nothing here yet.",
        "product_card": "{icon} <b>{name}</b>\n━━━━━━━━━━━━━━\n{description}\n\n💰 <b>{price} ETB</b>\n📦 {availability}",
        "stock_available": "{quantity} available",
        "stock_unavailable": "Out of stock",
        "stock_changed": "Sorry, this product is no longer available in the requested quantity. Please return to the shop and check the latest stock.",
        "ask_field": "✍️ Please send: <b>{label}</b>",
        "ask_field_optional": "✍️ Please send: <b>{label}</b>\n(optional — send - to skip)",
        "field_invalid": "That doesn't look right. Please try again.",
        "confirm_order": "🧾 <b>Order summary</b>\n━━━━━━━━━━━━━━\n{icon} {name}\n💰 <b>{price} ETB</b>{details}\n\nEverything correct?",
        "order_created": "✅ <b>Order {order} created</b>\n\n💳 How would you like to pay?",
        "no_methods": "😕 Payment is temporarily unavailable. Please try again later.",
        "choose_method": "💳 Choose a payment method for order <b>{order}</b>:",
        "send_text": "📝 Please send the SMS text (or the transaction number) as a message, not a picture.",
        "session_expired": "That session has expired. Please start again from the menu.",
        "pay_title": "💳 <b>Pay with {method}</b>",
        "pay_order": "🧾 Order:  <code>{order}</code>",
        "pay_item": "📦 Item:  {item}",
        "pay_amount": "💰 Amount:  <b>{amount} ETB</b>",
        "pay_send": "📤 <b>Send exactly {amount} ETB to:</b>",
        "pay_name": "👤 {name}",
        "pay_steps": "📋 <b>How to pay</b>",
        "pay_step_open": "1️⃣ Open {app}",
        "pay_step_send": "2️⃣ Send {amount} ETB to the {target} above",
        "pay_step_paste": "3️⃣ Paste the SMS you get from the bank ({providers}) here",
        "pay_important": "⚠️ <b>Good to know</b>",
        "pay_rule_exact": "• Send the exact amount — a different amount needs manual review.",
        "pay_rule_once": "• Each transaction number can be used once.",
        "pay_rule_auto": "• Verification is automatic and usually instant.",
        "pay_rule_manual": "• Payments above {cap} ETB are verified by our team, which can take a little longer.",
        "pay_rule_hold": "• This order is held for {minutes} minutes.",
        "pay_tip": "⚡ <i>Tip: paste the whole SMS (or just the transaction number) right after paying for the fastest verification.</i>",
        "proof_verified": "✅ <b>Payment verified!</b>\nOrder <b>{order}</b> is paid. We're preparing your item.",
        "proof_pending": "📨 Got it! We're waiting for the bank's confirmation SMS — this usually takes a few seconds. I'll message you here as soon as it's verified.",
        "proof_review": "⏳ Thanks! Your payment details are being checked by our team. This can take a little longer. I'll message you here with the result.",
        "proof_not_found": "🤔 I couldn't find a transaction number in that message.\nPlease paste the <b>whole SMS</b> you received from the bank, or send just the transaction number.",
        "bank_ask_account": "🏦 Please send the <b>last 4 digits of the CBE account</b> you paid from.",
        "bank_ask_name": "👤 Now send the <b>name on that account</b> (as it appears in CBE).",
        "bank_bad_account": "Please send at least 4 digits.",
        "claim_conflict": "⚠️ {detail}",
        "order_not_payable": "This order can no longer accept a payment ({status}).",
        "orders_title": "📦 <b>My orders</b>\n━━━━━━━━━━━━━━\nTap an order to see its details 👇",
        "orders_empty": "You have no orders yet.",
        "order_detail": "🧾 <b>Order {order}</b>\n━━━━━━━━━━━━━━\n📦 {items}\n💰 <b>{total} ETB</b>\n\n{progress}\n📌 {status}",
        "order_cancelled": "❌ Order {order} was cancelled.",
        "error_generic": "😕 Something went wrong. Please try again in a moment.",
        "error_unreachable": "🔌 I can't reach the shop system right now. Please try again shortly.",
        "flow_cancelled": "Cancelled.",
        "help": "📘 <b>Bot Guide</b>\n━━━━━━━━━━━━━━\n🛍 <b>Shop</b> — Browse products and pay with Telebirr, CBE Birr or CBE\n💳 <b>Payments</b> — Paste your bank SMS or transaction number to verify\n📦 <b>My orders</b> — Track pending, paid and delivered orders\n⏳ <b>Pending payments</b> — Finish payment for open orders\n👤 <b>Profile</b> — Your account details\n💬 <b>Support</b> — Help and answers\n📜 <b>Policies</b> — Refunds and warranty\n⌨️ Commands: /start /shop /orders /pending /profile /support /policies /help\n🔒 <b>Security</b> — Delivery happens only after your payment is verified.\n\n{support}",
        "support_line": "Need a person? Contact {contact}.",
        "support_none": "Need a person? Please contact support.",
        "n_paid": "✅ <b>Payment verified!</b> Order <b>{order}</b> is paid. We're preparing your item.",
        "n_review": "⏳ Order <b>{order}</b>: your payment is being checked by our team. This can take a little longer.",
        "n_rejected": "❌ Payment for order <b>{order}</b> was rejected. The order has been cancelled and its reserved stock released. If you still want the item, please place a new order or contact support.",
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
        "lang_set": "✅ Language set to English",
        "pick_option": "Pick an option 👇",
        "prog_payment": "Payment",
        "prog_processing": "Processing",
        "prog_done": "Delivered",
        "btn_pending": "⏳ Pending payments",
        "btn_profile": "👤 My profile",
        "btn_support": "💬 Support",
        "btn_policies": "📜 Policies",
        "btn_channel": "📣 Channel",
        "btn_campaigns": "🏷 Campaigns",
        "campaigns_title": "🏷 <b>Current campaigns</b>\\n━━━━━━━━━━━━━━\\nBrowse our active discount offers.",
        "campaigns_empty": "There are no active discount campaigns right now. Please check again later.",
        "campaign_item": "🎯 <b>{name}</b>",
        "campaign_reward_percentage": "💸 Discount: <b>{value}%</b>",
        "campaign_reward_fixed": "💸 Discount: <b>{value} {currency}</b>",
        "campaign_max_discount": "Maximum discount: {value} {currency}",
        "campaign_minimum_orders": "📦 Minimum paid orders: {count}",
        "campaign_minimum_purchase": "🛒 Minimum purchase: {value} {currency}",
        "campaign_remaining": "🎟 Remaining claims: {count}",
        "campaign_claim_button": "🎁 Claim this offer",
        "campaign_claim_success": "🎉 <b>Campaign claimed successfully!</b>\\nYour discount code: <code>{code}</code>\\nSave this code. The discount will be applied only when your order meets the campaign requirements.",
        "campaign_claim_failed": "⚠️ We couldn't claim this campaign. You may not meet its requirements, or the offer may no longer be available. Please contact support if needed.",
        "btn_referrals": "🎁 Referrals",
        "referrals_title": "🎁 <b>Referral rewards</b>\\n━━━━━━━━━━━━━━\\nInvite friends and earn rewards when they use eligible services.",
        "referrals_empty": "There are no active referral campaigns right now. Please check back later.",
        "referral_campaign": "🎯 <b>{name}</b>",
        "referral_progress": "Your progress:",
        "referral_pending": "⏳ Pending referrals: {count}",
        "referral_qualified": "✅ Qualified referrals: {count}",
        "referral_target": "🎯 Required referrals: {count}",
        "referral_reward": "🎁 Reward: {value} {currency} ({reward_type})",
        "referral_claim": "🏆 Reward status: {status}",
        "referral_invite": "🔗 Get invite link",
        "referral_link_ready": "Share this link with a friend. If they register through it and complete an eligible service, it can count toward your reward:",
        "referral_error": "Unable to load referral information right now. Please try again later.",
        "referral_invite_error": "Unable to create your invite link. Please try again later.",
        "btn_reviews": "⭐ Reviews",
        "btn_logs": "🧾 Bot logs",
        "btn_change_language": "🌐 Change language",
        "language_name": "English",
        "profile_none": "not set",
        "pending_title": "⏳ <b>Pending payments</b>\n━━━━━━━━━━━━━━\nThese orders are waiting for payment 👇",
        "pending_empty": "🎉 You have no pending payments.",
        "profile": "👤 <b>Your profile</b>\n━━━━━━━━━━━━━━\n🪪 Name: {name}\n🔗 Username: {username}\n🆔 ID: <code>{tid}</code>\n📅 Member since: {since}\n✅ Delivered orders: {delivered}\n📦 Total orders: {total}\n🌐 Language: {language}",
        "support": "💬 <b>Support</b>\n━━━━━━━━━━━━━━\nNeed help with an order or a payment? Send us your <b>order number</b> and a short description.\n\n{contact}\n\n<b>Quick answers</b>\n• <b>Paid but not delivered?</b> Verification is usually instant. Payments above {cap} ETB are checked by our team.\n• <b>Sent a different amount?</b> Contact support with your order number.\n• <b>Paid with a different method?</b> Send the transaction number anyway — we will check it.",
        "policies": "📜 <b>Our policies</b>\n━━━━━━━━━━━━━━\n1️⃣ <b>Payments</b>\nWe deliver only after your payment is verified against the bank's own confirmation SMS. Send the exact amount; a different amount is checked manually.\n\n2️⃣ <b>Refunds</b>\nIf your payment is verified but we cannot deliver your order, you are refunded in full. Payments sent by mistake (wrong amount or a duplicate) are reviewed case by case — contact support with your order number.\n\n3️⃣ <b>Warranty</b>\nProducts that state a warranty are covered for that period. If there is a problem we replace the service or refund you.\n\n4️⃣ <b>Our promise</b>\nWe are honest about what we sell, we verify every payment, and we answer every support request.",
    },
    "am": {
        "choose_language": "🌐 Please choose your language\nቋንቋ ይምረጡ",
        "welcome": "✨ <b>Bro Code 5G</b>\n<i>ፕሪሚየም ደንበኝነቶችና የዳታ ፓኬጆች — በፍጥነት።</i>\n\n⚡ ፈጣን ማረጋገጫ\n🔒 ደህንነቱ የተጠበቀ የሀገር ውስጥ ክፍያ\n🕒 ሁልጊዜ ክፍት\n\nለመጀመር ከታች ያለውን ቁልፍ ይጫኑ 👇",
        "menu_title": "👇 ምን ማድረግ ይፈልጋሉ?",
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
        "shop_title": "🛍 <b>ሱቅ</b>\n━━━━━━━━━━━━━━\nምድብ ይምረጡ 👇",
        "shop_empty": "ሱቁ አሁን ባዶ ነው። እባክዎ ቆይተው ይመለሱ።",
        "category_title": "{icon} <b>{name}</b>\n━━━━━━━━━━━━━━\n{description}",
        "category_empty": "እዚህ ገና ምንም የለም።",
        "product_card": "{icon} <b>{name}</b>\n━━━━━━━━━━━━━━\n{description}\n\n💰 <b>{price} ብር</b>\n📦 {availability}",
        "stock_available": "{quantity} በክምችት ውስጥ አለ",
        "stock_unavailable": "ከክምችት ውጭ ነው",
        "stock_changed": "ይቅርታ፣ ይህ ምርት በተፈለገው መጠን አሁን አይገኝም። እባክዎ ወደ ሱቁ ተመልሰው የቅርብ ጊዜ ክምችትን ይመልከቱ።",
        "ask_field": "✍️ እባክዎ ይላኩ: <b>{label}</b>",
        "ask_field_optional": "✍️ እባክዎ ይላኩ: <b>{label}</b>\n(አማራጭ — ለመዝለል - ይላኩ)",
        "field_invalid": "ይህ ትክክል አይመስልም። እባክዎ እንደገና ይሞክሩ።",
        "confirm_order": "🧾 <b>የትዕዛዝ ማጠቃለያ</b>\n━━━━━━━━━━━━━━\n{icon} {name}\n💰 <b>{price} ብር</b>{details}\n\nሁሉም ትክክል ነው?",
        "order_created": "✅ <b>ትዕዛዝ {order} ተፈጥሯል</b>\n\n💳 እንዴት መክፈል ይፈልጋሉ?",
        "no_methods": "😕 ክፍያ ለጊዜው አይገኝም። እባክዎ ቆይተው ይሞክሩ።",
        "choose_method": "💳 ለትዕዛዝ <b>{order}</b> የክፍያ መንገድ ይምረጡ:",
        "send_text": "📝 እባክዎ የSMS ጽሑፉን (ወይም የግብይት ቁጥሩን) በመልእክት ይላኩ፣ በምስል አይደለም።",
        "session_expired": "ይህ ክፍለ ጊዜ አልፏል። እባክዎ ከዋናው ዝርዝር እንደገና ይጀምሩ።",
        "pay_title": "💳 <b>በ{method} ይክፈሉ</b>",
        "pay_order": "🧾 ትዕዛዝ:  <code>{order}</code>",
        "pay_item": "📦 እቃ:  {item}",
        "pay_amount": "💰 መጠን:  <b>{amount} ብር</b>",
        "pay_send": "📤 <b>በትክክል {amount} ብር ወደዚህ ይላኩ:</b>",
        "pay_name": "👤 {name}",
        "pay_steps": "📋 <b>እንዴት እንደሚከፍሉ</b>",
        "pay_step_open": "1️⃣ {app} ይክፈቱ",
        "pay_step_send": "2️⃣ {amount} ብር ከላይ ወዳለው {target} ይላኩ",
        "pay_step_paste": "3️⃣ ከባንኩ ({providers}) የደረሰዎትን SMS እዚህ ይለጥፉ",
        "pay_important": "⚠️ <b>ማወቅ ያለብዎት</b>",
        "pay_rule_exact": "• ትክክለኛውን መጠን ይላኩ — የተለየ መጠን በሰው ማረጋገጫ ይታያል።",
        "pay_rule_once": "• እያንዳንዱ የግብይት ቁጥር አንድ ጊዜ ብቻ መጠቀም ይቻላል።",
        "pay_rule_auto": "• ማረጋገጫው በራስ-ሰር ሲሆን ብዙውን ጊዜ ወዲያውኑ ነው።",
        "pay_rule_manual": "• ከ{cap} ብር በላይ ክፍያዎች በቡድናችን ይረጋገጣሉ፤ ትንሽ ሊዘገይ ይችላል።",
        "pay_rule_hold": "• ይህ ትዕዛዝ ለ{minutes} ደቂቃ ይቆያል።",
        "pay_tip": "⚡ <i>ጠቃሚ ምክር: ከከፈሉ በኋላ ወዲያውኑ ሙሉውን SMS (ወይም የግብይት ቁጥሩን ብቻ) ይለጥፉ — ፈጣን ማረጋገጫ ያገኛሉ።</i>",
        "proof_verified": "✅ <b>ክፍያዎ ተረጋግጧል!</b>\nትዕዛዝ <b>{order}</b> ተከፍሏል። እቃዎን እያዘጋጀን ነው።",
        "proof_pending": "📨 ተቀብያለሁ! የባንኩን የማረጋገጫ SMS እየጠበቅን ነው — ብዙውን ጊዜ ጥቂት ሰከንዶች ይወስዳል። ሲረጋገጥ እዚሁ እነግርዎታለሁ።",
        "proof_review": "⏳ አመሰግናለሁ! የክፍያ መረጃዎ በቡድናችን እየታየ ነው። ትንሽ ሊዘገይ ይችላል። ውጤቱን እዚሁ እነግርዎታለሁ።",
        "proof_not_found": "🤔 በዚህ መልእክት ውስጥ የግብይት ቁጥር አላገኘሁም።\nእባክዎ ከባንኩ የደረሰዎትን <b>ሙሉ SMS</b> ይለጥፉ፣ ወይም የግብይት ቁጥሩን ብቻ ይላኩ።",
        "bank_ask_account": "🏦 እባክዎ የከፈሉበትን <b>የCBE አካውንት የመጨረሻ 4 አሃዞች</b> ይላኩ።",
        "bank_ask_name": "👤 አሁን በዚያ አካውንት ላይ ያለውን <b>ስም</b> ይላኩ (በCBE እንደሚታየው)።",
        "bank_bad_account": "እባክዎ ቢያንስ 4 አሃዞች ይላኩ።",
        "claim_conflict": "⚠️ {detail}",
        "order_not_payable": "ይህ ትዕዛዝ ክፍያ መቀበል አይችልም ({status})።",
        "orders_title": "📦 <b>ትዕዛዞቼ</b>\n━━━━━━━━━━━━━━\nዝርዝሩን ለማየት ትዕዛዝ ይጫኑ 👇",
        "orders_empty": "እስካሁን ምንም ትዕዛዝ የለዎትም።",
        "order_detail": "🧾 <b>ትዕዛዝ {order}</b>\n━━━━━━━━━━━━━━\n📦 {items}\n💰 <b>{total} ብር</b>\n\n{progress}\n📌 {status}",
        "order_cancelled": "❌ ትዕዛዝ {order} ተሰርዟል።",
        "error_generic": "😕 የሆነ ችግር ተፈጥሯል። እባክዎ ከጥቂት ጊዜ በኋላ ይሞክሩ።",
        "error_unreachable": "🔌 አሁን ከሱቅ ስርዓቱ ጋር መገናኘት አልቻልኩም። እባክዎ ትንሽ ቆይተው ይሞክሩ።",
        "flow_cancelled": "ተሰርዟል።",
        "help": "📘 <b>የቦት መመሪያ</b>\n━━━━━━━━━━━━━━\n🛍 <b>ሱቅ</b> — ምርቶችን ይመልከቱ፤ በቴሌብር፣ በCBE ብር ወይም በCBE ይክፈሉ\n💳 <b>ክፍያ</b> — ለማረጋገጥ የባንክ SMS ወይም የግብይት ቁጥር ይለጥፉ\n📦 <b>ትዕዛዞቼ</b> — በመጠበቅ ላይ፣ የተከፈሉና የደረሱ ትዕዛዞችን ይከታተሉ\n⏳ <b>ያልተጠናቀቁ ክፍያዎች</b> — ክፍያቸውን ያልጨረሱ ትዕዛዞችን ይጨርሱ\n👤 <b>መገለጫ</b> — የመለያዎ መረጃ\n💬 <b>ድጋፍ</b> — እገዛና መልሶች\n📜 <b>ፖሊሲዎች</b> — ገንዘብ ተመላሽና ዋስትና\n⌨️ ትዕዛዞች: /start /shop /orders /pending /profile /support /policies /help\n🔒 <b>ደህንነት</b> — እቃ የሚደርሰው ክፍያዎ ከተረጋገጠ በኋላ ብቻ ነው።\n\n{support}",
        "support_line": "ሰው ያስፈልግዎታል? {contact} ን ያግኙ።",
        "support_none": "ሰው ያስፈልግዎታል? እባክዎ ድጋፍ ሰጪውን ያግኙ።",
        "n_paid": "✅ <b>ክፍያዎ ተረጋግጧል!</b> ትዕዛዝ <b>{order}</b> ተከፍሏል። እቃዎን እያዘጋጀን ነው።",
        "n_review": "⏳ ትዕዛዝ <b>{order}</b>: ክፍያዎ በቡድናችን እየታየ ነው። ትንሽ ሊዘገይ ይችላል።",
        "n_rejected": "❌ የትዕዛዝ <b>{order}</b> ክፍያ ተቀባይነት አላገኘም። ትዕዛዙ ተሰርዟል፤ ለዚህ ትዕዛዝ የተያዘው እቃ ከክምችት ተለቋል። እቃውን አሁንም ከፈለጉ አዲስ ትዕዛዝ ያስገቡ ወይም ድጋፍ ሰጪውን ያግኙ።",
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
        "lang_set": "✅ ቋንቋ ወደ አማርኛ ተቀይሯል",
        "pick_option": "አንድ ይምረጡ 👇",
        "prog_payment": "ክፍያ",
        "prog_processing": "ሂደት",
        "prog_done": "ተጠናቋል",
        "btn_pending": "⏳ ያልተጠናቀቁ ክፍያዎች",
        "btn_profile": "👤 መገለጫዬ",
        "btn_support": "💬 ድጋፍ",
        "btn_policies": "📜 ፖሊሲዎች",
        "btn_channel": "📣 ቻናል",
        "btn_campaigns": "🏷 የቅናሽ ዘመቻዎች",
        "campaigns_title": "🏷 <b>አሁን ያሉ የቅናሽ ዘመቻዎች</b>\\n━━━━━━━━━━━━━━\\nያሉትን የቅናሽ አቅርቦቶች ይመልከቱ።",
        "campaigns_empty": "በአሁኑ ጊዜ ንቁ የቅናሽ ዘመቻ የለም። እባክዎ ቆይተው ይመለሱ።",
        "campaign_item": "🎯 <b>{name}</b>",
        "campaign_reward_percentage": "💸 ቅናሽ: <b>{value}%</b>",
        "campaign_reward_fixed": "💸 ቅናሽ: <b>{value} {currency}</b>",
        "campaign_max_discount": "ከፍተኛ ቅናሽ: {value} {currency}",
        "campaign_minimum_orders": "📦 የሚያስፈልጉ የተከፈሉ ትዕዛዞች: {count}",
        "campaign_minimum_purchase": "🛒 ዝቅተኛ የግዢ መጠን: {value} {currency}",
        "campaign_remaining": "🎟 የቀሩ የይገባኛል ጥያቄዎች: {count}",
        "campaign_claim_button": "🎁 ቅናሹን ያግኙ",
        "campaign_claim_success": "🎉 <b>ዘመቻውን በተሳካ ሁኔታ ጠይቀዋል!</b>\\nየቅናሽ ኮድዎ: <code>{code}</code>\\nይህን ኮድ ያስቀምጡና ትዕዛዝ ሲያዙ የዘመቻውን መመሪያ ይከተሉ።",
        "campaign_claim_failed": "⚠️ ይህን ዘመቻ መጠየቅ አልተቻለም። መስፈርቶቹን ላያሟሉ ወይም አቅርቦቱ ላይኖር ይችላል። ድጋፍ ሰጪውን ያግኙ።",
        "btn_referrals": "🎁 የሪፈራል ሽልማቶች",
        "referrals_title": "🎁 <b>የሪፈራል ሽልማቶች</b>\\n━━━━━━━━━━━━━━\\nጓደኞችዎን ይጋብዙ፤ ተገቢ አገልግሎት ሲጠቀሙ ሽልማት ያግኙ።",
        "referrals_empty": "በአሁኑ ጊዜ ንቁ የሪፈራል ዘመቻ የለም። እባክዎ ቆይተው ይመለሱ።",
        "referral_campaign": "🎯 <b>{name}</b>",
        "referral_progress": "የእርስዎ እድገት:",
        "referral_pending": "⏳ በመጠባበቅ ላይ ያሉ: {count}",
        "referral_qualified": "✅ የተሟሉ ሪፈራሎች: {count}",
        "referral_target": "🎯 የሚያስፈልጉ ሪፈራሎች: {count}",
        "referral_reward": "🎁 ሽልማት: {value} {currency} ({reward_type})",
        "referral_claim": "🏆 የሽልማት ሁኔታ: {status}",
        "referral_invite": "🔗 የግብዣ ሊንክ ያግኙ",
        "referral_link_ready": "ይህን ሊንክ ለጓደኛዎ ያጋሩ። በዚህ ሊንክ ከተመዘገበና ተገቢ አገልግሎት ከተጠቀመ ሪፈራሉ ለሽልማትዎ ሊቆጠር ይችላል:",
        "referral_error": "የሪፈራል መረጃን አሁን ማግኘት አልተቻለም። እባክዎ ቆይተው ይሞክሩ።",
        "referral_invite_error": "የግብዣ ሊንክ መፍጠር አልተቻለም። እባክዎ እንደገና ይሞክሩ።",
        "btn_reviews": "⭐ አስተያየቶች",
        "btn_logs": "🧾 የቦት መዝገብ",
        "btn_change_language": "🌐 ቋንቋ ቀይር",
        "language_name": "አማርኛ",
        "profile_none": "አልተዘጋጀም",
        "pending_title": "⏳ <b>ያልተጠናቀቁ ክፍያዎች</b>\n━━━━━━━━━━━━━━\nክፍያ የሚጠብቁ ትዕዛዞች 👇",
        "pending_empty": "🎉 ምንም ያልተጠናቀቀ ክፍያ የለዎትም።",
        "profile": "👤 <b>መገለጫዎ</b>\n━━━━━━━━━━━━━━\n🪪 ስም: {name}\n🔗 የተጠቃሚ ስም: {username}\n🆔 መለያ: <code>{tid}</code>\n📅 አባል ከ: {since}\n✅ የደረሱ ትዕዛዞች: {delivered}\n📦 ጠቅላላ ትዕዛዞች: {total}\n🌐 ቋንቋ: {language}",
        "support": "💬 <b>ድጋፍ</b>\n━━━━━━━━━━━━━━\nስለ ትዕዛዝ ወይም ክፍያ እገዛ ይፈልጋሉ? <b>የትዕዛዝ ቁጥርዎን</b> እና አጭር መግለጫ ይላኩልን።\n\n{contact}\n\n<b>ፈጣን መልሶች</b>\n• <b>ከፍያለሁ ግን አልደረሰኝም?</b> ማረጋገጫው ብዙውን ጊዜ ወዲያውኑ ነው። ከ{cap} ብር በላይ የሆኑ በቡድናችን ይታያሉ።\n• <b>የተለየ መጠን ልኬያለሁ?</b> የትዕዛዝ ቁጥርዎን ይዘው ድጋፍ ሰጪውን ያግኙ።\n• <b>በሌላ መንገድ ከፍያለሁ?</b> የግብይት ቁጥሩን ይላኩ — እኛ እናጣራለን።",
        "policies": "📜 <b>ፖሊሲዎቻችን</b>\n━━━━━━━━━━━━━━\n1️⃣ <b>ክፍያዎች</b>\nእቃ የምናደርሰው ክፍያዎ ከባንኩ የማረጋገጫ SMS ጋር ከተረጋገጠ በኋላ ብቻ ነው። ትክክለኛውን መጠን ይላኩ፤ የተለየ መጠን በሰው ይታያል።\n\n2️⃣ <b>ገንዘብ ተመላሽ</b>\nክፍያዎ ተረጋግጦ ትዕዛዝዎን ማድረስ ካልቻልን ሙሉ ገንዘብዎ ይመለሳል። በስህተት የተላኩ ክፍያዎች (የተሳሳተ መጠን ወይም ድግግሞሽ) እያንዳንዳቸው ይታያሉ — የትዕዛዝ ቁጥርዎን ይዘው ድጋፍ ሰጪውን ያግኙ።\n\n3️⃣ <b>ዋስትና</b>\nዋስትና የተጠቀሰባቸው ምርቶች በዚያ ጊዜ ውስጥ ይሸፈናሉ። ችግር ካለ አገልግሎቱን እንተካለን ወይም ገንዘብ እንመልሳለን።\n\n4️⃣ <b>ቃላችን</b>\nስለምንሸጠው ነገር ሐቀኞች ነን፤ እያንዳንዱን ክፍያ እናረጋግጣለን፤ ለእያንዳንዱ የድጋፍ ጥያቄ ምላሽ እንሰጣለን።",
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


# ---------------------------------------------------------------- menu labels (persistent bottom bar)
MENU_LABELS: dict[str, set[str]] = {
    action: {TEXTS[lang][f"btn_{action}"] for lang in LANGS}
    for action in ("shop", "orders", "pending", "profile", "support", "language", "help", "policies", "campaigns", "referrals")
}

# ---------------------------------------------------------------- icons picked from a name
_ICON_RULES = [
    (("premium",), "⭐"), (("stars",), "🌟"), (("telegram",), "✈️"), (("spotify",), "🎧"),
    (("snap",), "👻"), (("gemini",), "✨"), (("chatgpt", "openai", "gpt"), "🤖"), (("tiktok", "tik tok"), "🎵"),
    (("netflix",), "🎬"), (("youtube",), "▶️"), (("safaricom",), "🟢"), (("ethio", "telecom"), "📶"),
    (("mega", "data", "gb", "mb"), "📶"), (("unlimited",), "♾️"), (("airtime", "recharge"), "📞"),
    (("daily",), "📅"), (("weekly",), "🗓️"), (("monthly", "month"), "📆"),
]


def category_icon(name: str | None, default: str = "📦") -> str:
    lowered = (name or "").lower()
    for keywords, icon in _ICON_RULES:
        if any(word in lowered for word in keywords):
            return icon
    return default


# ---------------------------------------------------------------- helpers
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


def progress_line(lang: str, status: str) -> str:
    """A small three-step tracker: Payment, Processing, Delivered."""
    marks = {
        "pending_payment": ("⏳", "▫️", "▫️"),
        "payment_submitted": ("⏳", "▫️", "▫️"),
        "paid": ("✅", "⏳", "▫️"),
        "processing": ("✅", "⏳", "▫️"),
        "completed": ("✅", "✅", "✅"),
    }.get(status)
    if marks is None:
        return ""
    return "\n".join([
        f"{marks[0]} {t(lang, 'prog_payment')}",
        f"{marks[1]} {t(lang, 'prog_processing')}",
        f"{marks[2]} {t(lang, 'prog_done')}",
    ])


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
    """The payment screen: a card with the account in a highlighted box and numbered steps."""
    names = _method(lang, method)
    amount_text = money(amount)

    blocks = []
    for account in accounts:
        lines = [
            f"🏦 {names['number']}",
            f"<code>{esc(account['account_number'])}</code>",
            t(lang, "pay_name", name=esc(account["account_name"])),
        ]
        if account.get("instructions"):
            lines.append(f"ℹ️ {esc(account['instructions'])}")
        blocks.append("\n".join(lines))
    account_box = "<blockquote>" + "\n\n".join(blocks) + "</blockquote>"

    if Decimal(str(amount)) > Decimal(str(cap)):
        verification_rule = t(lang, "pay_rule_manual", cap=money(cap))
    else:
        verification_rule = t(lang, "pay_rule_auto")

    return "\n".join([
        t(lang, "pay_title", method=names["name"]),
        HEADER,
        t(lang, "pay_order", order=esc(order_number)),
        t(lang, "pay_item", item=esc(item)),
        t(lang, "pay_amount", amount=amount_text),
        "",
        t(lang, "pay_send", amount=amount_text),
        account_box,
        "",
        t(lang, "pay_steps"),
        t(lang, "pay_step_open", app=names["app"]),
        t(lang, "pay_step_send", amount=amount_text, target=names["target"]),
        t(lang, "pay_step_paste", providers=names["providers"]),
        "",
        t(lang, "pay_important"),
        t(lang, "pay_rule_exact"),
        t(lang, "pay_rule_once"),
        verification_rule,
        t(lang, "pay_rule_hold", minutes=hold_minutes),
        "",
        t(lang, "pay_tip"),
    ])
