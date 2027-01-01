"""Every user-facing text, in English and Amharic. No Telegram imports, so it is easy to test.

Edit the wording here: one file controls how the whole bot reads and looks.
Amharic wording should be read once by a native speaker before launch.
"""
from __future__ import annotations

import html
import re
from decimal import Decimal, InvalidOperation

from bot.visual import button_text, custom_emoji, visual_key_for_name

HEADER = "━━━━━━━━━━━━━━"
LANGS = ("en", "am")

TEXTS: dict[str, dict[str, str]] = {
    "en": {
        "choose_language": "🌐 Please choose your language\nቋንቋ ይምረጡ",
        "welcome": (
            custom_emoji("brand") + " <b>BROCODE STORE</b>\n"
            "<i>Your digital essentials, made simple.</i>\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            + custom_emoji("payments") + " Fast payment verification\n"
            + custom_emoji("welcome_wallet") + " Convenient local payment options\n"
            + custom_emoji("welcome_gift") + " Digital subscriptions & data bundles\n\n"
            "Choose where to start below " + custom_emoji("welcome_prompt")
        ),
        "menu_title": custom_emoji('brand') + " <b>WELCOME TO BRO CODE</b>\n━━━━━━━━━━━━━━━━━━\nWhat would you like to do today? " + custom_emoji("welcome_prompt"),
        "btn_shop": "🛍 Shop",
        "btn_cart": "🛒 Cart",
        "btn_available_products": "Available products",
        "available_products_title": "<b>Currently Available Products ({count})</b>",
        "available_products_empty": "There are no products in stock right now.",
        "available_products_price": "Price per unit",
        "available_products_stock": "In stock",
        "available_products_header": "<b>PRODUCT │ PRICE / UNIT │ STOCK</b>",
        "available_products_product": "PRODUCT",
        "btn_orders": "📦 My orders",
        "btn_language": "🌐 Language",
        "btn_help": "❓ Help",
        "btn_back": "⬅️ Back",
        "btn_go_to_shop": "Go to Shop",
        "btn_menu": "🏠 Menu",
        "btn_buy_now": "Buy now ➜",
        "btn_buy_myself": "Buy for Myself",
        "btn_gift_product": "Gift This Product",
        "btn_enter_recipient": "Enter recipient details",
        "btn_add_to_cart": "🛒 Add to cart",
        "cart_item_added": "✅ <b>{name}</b> was added to your cart.",
        "cart_title": "🛒 <b>YOUR CART</b>\n━━━━━━━━━━━━━━━━━━\n{items}\n\n<b>Subtotal: {subtotal} {currency}</b>",
        "cart_empty": "🛒 <b>Your cart is empty.</b>\nBrowse the shop and add products to your cart.",
        "cart_item_missing": "That cart item is no longer available. Your cart has been refreshed.",
        "cart_stock_changed": "The available stock changed. Please review your cart and try again.",
        "cart_checkout_unavailable": "Your cart could not be checked out. It may be empty or stock may have changed. Please review it and try again.",
        "btn_checkout": "✅ Checkout",
        "btn_apply_reward": "🎟 Apply reward code",
        "btn_change_reward": "🔄 Change code",
        "btn_remove_reward": "✖ Remove code",
        "cart_reward_prompt": "🎟 <b>Enter your reward code</b>\nSend the code as a message. You can also use /cancel to stop.",
        "cart_reward_invalid": "❌ <b>Reward code not applied</b>\n{message}\n\nYou can try another code.",
        "reward_code_unavailable": "This reward code is no longer available. Please try another code.",
        "cart_reward_preview": (
            "🎟 <b>REWARD CODE PREVIEW</b>\n"
            "Original subtotal: {subtotal} {currency}\n"
            "Eligible subtotal: {eligible} {currency}\n"
            "Discount: <b>−{discount} {currency}</b>\n"
            "Estimated total: <b>{total} {currency}</b>\n\n"
            "<i>Provisional only. The code and discount will be revalidated at checkout.</i>"
        ),
        "btn_remove": "🗑 Remove",
        "btn_continue_shopping": "🛍 Continue shopping",
        "btn_view_cart": "🛒 View cart",
        "product_notification_new": (
            "{badge} <b>NEW PRODUCT</b>\n\n"
            "{icon} <b>{name}</b>\n{description}\n\n"
            + custom_emoji("money") + " <b>{price} {currency}</b>\n"
            + custom_emoji("quantity") + " {quantity} available"
        ),
        "product_notification_back_in_stock": (
            "{badge} <b>BACK IN STOCK</b>\n\n"
            "{icon} <b>{name}</b>\n{description}\n\n"
            + custom_emoji("money") + " <b>{price} {currency}</b>\n"
            + custom_emoji("quantity") + " {quantity} available"
        ),
        "btn_order_now": "🛒 Order now",
        "btn_confirm": "✅ Confirm order",
        "btn_cancel": "❌ Cancel",
        "btn_cancel_order": "❌ Cancel order",
        "btn_pay": "💳 Pay now",
        "btn_change_method": "🔄 Change payment method",
        "shop_title": custom_emoji('store') + " <b>BRO CODE STORE</b>\n━━━━━━━━━━━━━━━━━━\n<i>Digital services, all in one place.</i>\n\nChoose a category to explore 👇",
        "shop_empty": "The shop is empty right now. Please check back soon.",
        "category_title": "{icon} <b>{name}</b>\n━━━━━━━━━━━━━━━━━━\n<i>{description}</i>\n\n<b>EXPLORE PRODUCTS</b>\nChoose an option below 👇",
        "category_empty": "Nothing here yet.",
        "product_card": "{icon} <b>{name}</b>\n━━━━━━━━━━━━━━━━━━\n{description}\n\n<blockquote>💰 <b>PRICE</b>\n<b>{price}</b></blockquote>\n📦 <b>AVAILABILITY</b>\n{availability}",
        "stock_available": "{quantity} available",
        "stock_unavailable": "Out of stock",
        "mobile_card_from_price": "From 50 ETB",
        "mobile_card_stock_available": "{amount} ETB face value available",
        "mobile_card_edit_amount": "Edit face value",
        "mobile_card_amount_prompt": "Enter the Mobile Card face value in whole ETB (minimum 50 ETB).",
        "mobile_card_amount_invalid": "Enter a whole-number amount of at least 50 ETB.",
        "mobile_card_gift_unavailable": "Mobile Cards cannot be ordered as gifts.",
        "mobile_card_face_value": "Face value",
        "mobile_card_selling_price": "Selling price",
        "usdt_address_prompt_bep20": 'Enter your USDT-BEP20 address(send * or # to skip)',
        "usdt_address_prompt_polygon": 'Enter your USDT-Polygon address',
        "usdt_address_switch_polygon": 'Need Polygon instead?',
        "usdt_address_switch_bep20": 'Need BEP20 instead?',
        "usdt_amount_prompt": 'Enter the USDT amount (minimum 1 USDT, up to 6 decimal places).',
        "usdt_budget_prompt": 'Enter your ETB budget as a whole number.',
        "usdt_amount_invalid": 'Enter a valid USDT amount of at least 1, with no more than 6 decimal places.',
        "usdt_budget_invalid": 'Enter a whole-number ETB budget.',
        "usdt_minimum_not_met": 'Your budget is not enough to buy 1 USDT.',
        "usdt_stock_unavailable": 'The requested USDT amount exceeds available balance.',
        "usdt_rate_label": 'Rate',
        "usdt_payable_label": 'Payable',
        "usdt_amount_label": 'USDT amount',
        "usdt_edit_amount": 'Edit USDT amount',
        "usdt_mode_amount": 'Enter USDT instead',
        "usdt_mode_budget": 'Enter ETB budget instead',
        "usdt_amount_available": '{amount} USDT available',
        "usdt_gift_unavailable": 'USDT products cannot be ordered as gifts.',
        "usdt_reward_unavailable": 'Discount and reward codes cannot be used for USDT products.',
        "review_phone": "Phone",
        "review_value": "Value",
        "review_discount": "Discount",
        "stock_changed": "Sorry, this product is no longer available in the requested quantity. Please return to the shop and check the latest stock.",
        "ask_field": "✍️ Please send: <b>{label}</b>",
        "ask_field_optional": "✍️ Please send: <b>{label}</b>\n(optional: send * or # to skip)",
        "crypto_address_caution": "<tg-emoji emoji-id=\"5420323339723881652\">⚠️</tg-emoji> <b>CAUTION:</b> Make sure the addresses are correct and belong to you. Verify the network and address carefully. You may permanently lose your money if you use an incorrect address.",
        "field_invalid": "That doesn't look right. Please try again.",
        "confirm_order": "🧾 <b>REVIEW ORDER</b>\n\n{icon} <b>Item:</b> {name}{details}\n\n<b>Total: {price} ETB</b>\n\n<i>Tap below to proceed.</i>",
        "order_created": custom_emoji('success') + " <b>ORDER CREATED</b>\n━━━━━━━━━━━━━━━━━━\nOrder: <code>{order}</code>\n\nYour order is ready for payment.\nChoose a payment method below 👇",
        "no_methods": "😕 Payment is temporarily unavailable. Please try again later.",
        "choose_method": "💳 Choose a payment method for order <b>{order}</b>:",
        "send_text": "📝 Please send the SMS text (or the transaction number) as a message, not a picture.",
        "session_expired": "That session has expired. Please start again from the menu.",
        "pay_title": custom_emoji('payments') + " <b>COMPLETE YOUR PAYMENT</b>\n━━━━━━━━━━━━━━━━━━\n{method}",
        "pay_order": "🧾 Order: <code>{order}</code>",
        "pay_item": "📦 Item: {item}",
        "pay_amount": "💰 <b>TOTAL TO PAY: {amount} ETB</b>",
        "pay_send": "📤 <b>Send exactly {amount} ETB to this account:</b>",
        "pay_name": "👤 {name}",
        "pay_steps": "📋 <b>PAYMENT STEPS</b>",
        "pay_step_open": "1️⃣ Open {app}",
        "pay_step_send": "2️⃣ Send {amount} ETB to the {target} above",
        "pay_step_paste": "3️⃣ Paste the SMS you get from the bank ({providers}) here",
        "pay_bank_transfer_note": "If you paid from Telebirr to CBE Bank, use the CBE Bank transaction number starting with <b>FT</b>, not the Telebirr number starting with <b>DL</b>. You can paste the full Telebirr SMS; we will identify the bank number.",
        "pay_important": custom_emoji('warning') + " <b>IMPORTANT PAYMENT NOTES</b>",
        "pay_rule_exact": "• Send the exact amount — a different amount needs manual review.",
        "pay_rule_once": "• Each transaction number can be used once.",
        "pay_rule_auto": "• Verification is automatic and usually instant.",
        "pay_rule_manual": "• Payments above {cap} ETB are checked by our team. This may take a little longer.",
        "pay_rule_hold": "• This order is held for {minutes} minutes.",
        "pay_tip": "⚡ <i>Tip: paste the whole SMS (or just the transaction number) right after paying for the fastest verification.</i>",
        "proof_verified": custom_emoji('success') + " <b>Payment verified!</b>\nOrder <b>{order}</b> is paid. We're preparing your item.",
        "proof_pending": custom_emoji('pending') + " Got it! We're waiting for the bank's confirmation SMS — this usually takes a few seconds. I'll message you here as soon as it's verified.",
        "proof_review": custom_emoji('pending') + " Thanks! Your payment details are being checked by our team. This can take a little longer. I'll message you here with the result.",
        "proof_not_found": "🤔 I couldn't find a transaction number in that message.\nPlease paste the <b>whole SMS</b> you received from the bank, or send just the transaction number.",
        "bank_ask_account": "🏦 Please send the <b>last 4 digits of the CBE account</b> you paid from.",
        "bank_ask_name": "👤 Now send the <b>name on that account</b> (as it appears in CBE).",
        "bank_bad_account": "Please send at least 4 digits.",
        "claim_conflict": "⚠️ We could not submit your payment proof. Please check your order and try again. If the problem continues, contact support.",
        "order_cancel_conflict": "⚠️ This order can no longer be cancelled. Please refresh its status.",
        "order_not_payable": "This order can no longer accept a payment ({status}).",
        "orders_title": "📦 <b>YOUR ORDERS</b>\n━━━━━━━━━━━━━━━━━━\n<i>View an order to check its status and details.</i>\n\nSelect an order below 👇",
        "orders_empty": "You have no orders yet.",
        "order_detail": "🧾 <b>ORDER DETAILS</b>\n━━━━━━━━━━━━━━━━━━\n🔖 Order: <code>{order}</code>\n\n📦 <b>ITEMS</b>\n{items}\n\n💰 <b>TOTAL: {total} ETB</b>\n\n📍 <b>ORDER PROGRESS</b>\n{progress}\n\nCurrent status: {status}",
        "order_cancelled": custom_emoji("status_cancelled") + " Order {order} was cancelled.",
        "error_generic": "😕 Something went wrong. Please try again in a moment.",
        "wallet_insufficient_balance": "💰 Your wallet balance is too low for this payment. Please top up your wallet or choose another payment method.",
        "error_unreachable": "🔌 I can't reach the shop system right now. Please try again shortly.",
        "flow_cancelled": "Cancelled.",
        "help": (
            custom_emoji("help") + " <b>BRO CODE GUIDE</b>\n"
            "━━━━━━━━━━━━━━━━━━\n\n"
            + custom_emoji("profile") + " <b>ACCOUNT</b>\n"
            "Start the bot and complete the language step to register. Use Profile to view your account information.\n\n"
            + custom_emoji("store") + " <b>PRODUCTS & CART</b>\n"
            "Browse products and services, check their details, prices and availability, and add items to your cart. Open your cart to review items, change quantities, or remove them before checkout.\n\n"
            + custom_emoji("products") + " <b>MY ORDERS</b>\n"
            "View order details and track payment, processing, and delivery status. Use Pending Payments inside My Orders to find orders awaiting payment. You can cancel an order only while its status is Pending Payment. Orders in other statuses cannot be cancelled through the bot. Contact Support if you need help.\n\n"
            + custom_emoji("payments") + " <b>PAYMENTS</b>\n"
            "Available order payment methods include Telebirr, CBE Birr, CBE Bank Transfer, and Wallet for eligible orders. Follow the instructions and pay the exact amount. Orders are processed after payment verification; some payments may need manual review.\n\n"
            + custom_emoji("welcome_wallet") + " <b>WALLET</b>\n"
            "View your balance and transaction history, make eligible wallet payments, and submit deposits using Telebirr or CBE Bank Transfer. CBE deposits require the official receipt link. Deposits are credited after verification. Wallet withdrawals are not supported.\n\n"
            + custom_emoji("featured") + " <b>Campaigns & Rewards</b>\n"
            "Explore discount campaigns, referral campaigns, milestone campaigns, and lucky draws. Each campaign has its own eligibility rules, dates, limits, and rewards. To qualify for referral campaigns, the invited friend must register through your campaign invite link and complete a service listed as eligible. Registration alone does not qualify. Airtime or data purchases count only if that service is listed as eligible. Check campaign details and your reward or claim status in the bot.\n\n"
            + custom_emoji("support") + " <b>SUPPORT</b>\n"
            "For product, cart, order, payment, wallet, campaign, or reward problems, use Support and include the relevant order or transaction reference. Do not share passwords or PINs.\n\n"
            + "<b>PRIVACY & POLICIES</b>\n"
            "Your Telegram account identifies your customer account. Account, order, and payment references are used to provide the service and investigate support requests. Read Policies for checkout, payment, cancellation, refund, delivery, and campaign conditions.\n\n"
            + "{support}"
        ),
        "support_line": "Need a person? Contact {contact}.",
        "support_none": "Need a person? Please contact support.",
        "n_paid": custom_emoji("status_paid") + " <b>Payment verified!</b> Order <b>{order}</b> is paid. We're preparing your item.",
        "n_review": custom_emoji('pending') + " Order <b>{order}</b>: your payment is being checked by our team. This can take a little longer.",
        "n_rejected": "❌ Payment for order <b>{order}</b> was rejected. The order has been cancelled and its reserved stock released. If you still want the item, please place a new order or contact support.",
        "n_processing": custom_emoji('processing') + " Order <b>{order}</b> is being processed.",
        "n_completed": custom_emoji('celebration') + " Order <b>{order}</b> is complete. Thank you for choosing Bro Code!",
        "n_cancelled": custom_emoji("status_cancelled") + " Order <b>{order}</b> was cancelled.",
        "n_expired": custom_emoji("status_expired") + " Order <b>{order}</b> expired because no payment arrived in time. You can place a new order any time.",
        "n_refunded": "↩️ Order <b>{order}</b> was refunded.",
        "status_pending_payment": "Waiting for payment",
        "status_payment_submitted": "Checking payment",
        "status_paid": custom_emoji("status_paid") + " Paid",
        "status_processing": "Processing 🛠",
        "status_completed": custom_emoji("celebration") + " Completed",
        "status_cancelled": custom_emoji("status_cancelled") + " Cancelled",
        "status_expired": custom_emoji("status_expired") + " Expired",
        "status_refunded": "Refunded",
        "lang_set": "✅ Language set to English",
        "pick_option": "Pick an option 👇",
        "prog_payment": "Payment",
        "prog_processing": "Processing",
        "prog_done": "Delivered",
        "btn_pending": "🟡 Pending payments",
        "btn_profile": "👤 My profile",
        "btn_wallet": "👛 Wallet",
        "wallet_coming_soon": "👛 <b>Wallet</b>\n━━━━━━━━━━━━━━\nThe Wallet feature is coming soon. Stay tuned!",

        "wallet_title": "👛 <b>MY WALLET</b>",
        "wallet_overview": "Available balance: <b>{balance} {currency}</b>",
        "wallet_btn_deposit": "➕ Deposit funds",
        "wallet_btn_deposit_history": "🧾 Deposit history",
        "wallet_btn_transactions": "📊 Transactions",
        "wallet_btn_refresh": "🔄 Refresh balance",
        "wallet_deposit_title": "➕ <b>ADD FUNDS</b>\nChoose a deposit method:",
        "wallet_no_receiving_accounts": "No active receiving accounts are available for this method. Please try again later.",
        "wallet_deposit_amount_prompt": "Enter the deposit amount in ETB:",
        "wallet_deposit_reference_prompt": "Enter the transaction reference (4–100 characters):",
        "wallet_deposit_bank_transfer_reference_prompt": (
            "For CBE Bank Transfer deposits, submit only your official CBE receipt "
            "link. Do not enter a transaction number or paste receipt text.\n\n"
            "Paste the CBE receipt link (HTTPS) below:"
        ),
        "wallet_deposit_invalid_cbe_receipt_link": (
            "⚠️ Please submit only the official HTTPS CBE receipt link for a "
            "CBE Bank Transfer deposit."
        ),
        "wallet_deposit_submitted": "✅ <b>Deposit submitted</b>\nAmount: <b>{amount} {currency}</b>\nStatus: <b>{status}</b>\nYour wallet balance updates only after verification.",
        "wallet_deposit_invalid_amount": "⚠️ Enter a positive amount with no more than 2 decimal places.",
        "wallet_deposit_invalid_reference": "⚠️ The reference must contain 4–100 characters. Try again.",
        "wallet_deposits_title": "🧾 <b>DEPOSIT HISTORY</b>",
        "wallet_transactions_title": "📊 <b>WALLET TRANSACTIONS</b>",
        "wallet_deposits_empty": "You have no wallet deposits yet.",
        "wallet_transactions_empty": "You have no wallet transactions yet.",
        "wallet_deposit_item": "💳 <b>{amount} {currency}</b> — {status}\nReference: <code>{reference}</code>\nDate: {date}",
        "wallet_transaction_item": "• <b>{type}</b>: {amount} {currency}\nBalance after: {balance} {currency}\nDate: {date}",
        "wallet_status_pending": "Pending verification",
        "wallet_status_needs_review": "Under review",
        "wallet_status_verified": "Verified",
        "wallet_status_rejected": "Rejected",
        "wallet_cancelled": "Wallet operation cancelled.",
        "personal_gift_assigned_notification": "🎁 <b>You received a personal gift!</b>\nCampaign: <b>{campaign_name}</b>\nReward: <b>{reward_value} {currency}</b> ({reward_type})\nItem: {product_name}",
        "reward_delivery_completed_notification": "✅ <b>Your reward has been delivered!</b>\nCampaign: <b>{campaign_name}</b>\nItem: {product_name}\nView delivery information in <b>Profile → My Rewards</b>.",
        "milestone_reward_wallet_notification": "\U0001f389 <b>Your milestone reward has been credited!</b>\nCampaign: <b>{campaign_name}</b>\nReward: {reward_value} {currency}\nView it in <b>Profile \u2192 My Rewards</b>.",
        "milestone_reward_delivery_notification": "\U0001f389 <b>Your milestone reward has been awarded!</b>\nCampaign: <b>{campaign_name}</b>\nItem: {product_name}\nDelivery is pending. Track it in <b>Profile \u2192 My Rewards</b>.",
        "referral_reward_wallet_notification": "\U0001f389 <b>Your referral reward has been credited!</b>\nCampaign: <b>{campaign_name}</b>\nReward: {reward_value} {currency}\nView it in <b>Profile \u2192 My Rewards</b>.",
        "referral_reward_delivery_notification": "\U0001f389 <b>Your referral reward has been awarded!</b>\nCampaign: <b>{campaign_name}</b>\nReward: {reward_value} {currency}\nDelivery is pending. Track it in <b>Profile \u2192 My Rewards</b>.",
        "wallet_deposit_verified_notification": "✅ <b>Wallet deposit verified!</b>\nAmount: <b>{amount} {currency}</b>\nMethod: {method}\nReference: <code>{reference}</code>\nThe funds have been credited to your wallet.",
        "wallet_deposit_rejected_notification": "❌ <b>Wallet deposit not approved</b>\nAmount: <b>{amount} {currency}</b>\nMethod: {method}\nReference: <code>{reference}</code>\nPlease contact support if you need help.",
        "wallet_transaction_debited_notification": "💳 <b>Wallet payment completed</b>\nDeducted: <b>{amount} {currency}</b>\nRemaining balance: <b>{balance} {currency}</b>",
        "wallet_transaction_refunded_notification": "↩️ <b>Wallet refund received</b>\nCredited: <b>{amount} {currency}</b>\nUpdated balance: <b>{balance} {currency}</b>",
        "wallet_deposit_admin_approved_notification": "✅ <b>Wallet deposit manually approved</b>\nCustomer: {customer}\nTelegram: <code>{telegram_id}</code>\nAmount: <b>{amount} {currency}</b>\nMethod: {method}\nReference: <code>{reference}</code>\nVerification: {verification}",
        "wallet_payment_success": "✅ <b>Wallet payment successful!</b>\nOrder: <b>{order}</b>\nAmount: <b>{amount} {currency}</b>",
        "wallet_payment_insufficient": "⚠️ Your wallet balance is insufficient. Deposit funds or choose another payment method.",
        "btn_support": "💬 Support",
        "btn_policies": "📜 Policies",
        "subscription_required": "To use Bro Code Store, join the two channels and the Live Store Activity group below, then tap Verify membership.",
        "subscription_check_failed": "We couldn't verify your membership. Please check your internet connection and try again.",
        "subscription_verify": "I've Joined - Verify",
        "subscription_join_channel1": "Join Discount Channels",
        "subscription_join_channel2": "Join Brocode Services",
        "subscription_join_channel3": "Join Live Store Activity Group",
        "btn_channel": "📣 Channels",
        "btn_campaigns": "🏷 Campaigns",
        "campaigns_title": custom_emoji('featured') + " <b>EXCLUSIVE OFFERS</b>\n━━━━━━━━━━━━━━━━━━\n<i>Explore available discounts and claim an offer.</i>",
        "campaigns_empty": "There are no active discount campaigns right now. Please check again later.",
        "campaign_announcement_title": "\U0001f4e2 <b>NEW CAMPAIGN</b>",
        "campaign_announcement_type_discount": "Campaign type: Discount",
        "campaign_announcement_type_personal_gift": "Campaign type: Personal gift",
        "campaign_announcement_type_referral": "Campaign type: Referral",
        "campaign_announcement_type_milestone": "Campaign type: Milestone",
        "campaign_announcement_type_lucky_draw": "Campaign type: Lucky draw",
        "campaign_announcement_reward": "Reward: <b>{reward_type}</b>",
        "campaign_announcement_reward_quantity": "Quantity: {count}",
        "campaign_announcement_reward_percentage": "Discount",
        "campaign_announcement_reward_fixed_amount": "Fixed discount",
        "campaign_announcement_reward_store_credit": "Wallet credit",
        "campaign_announcement_reward_free_addon": "Free add-on",
        "campaign_announcement_reward_physical_gift": "Physical gift",
        "campaign_announcement_reward_draw_entry": "Draw entry",
        "campaign_announcement_requirements": "<b>Participation requirements and limits:</b>",
        "campaign_announcement_minimum_orders": "Minimum paid orders: {count}",
        "campaign_announcement_referrals": "Required qualified referrals: {count}",
        "campaign_announcement_minimum_purchase": "Minimum purchase: {value} {currency}",
        "campaign_announcement_minimum_qualifying": "Minimum qualifying order: {value} {currency}",
        "campaign_announcement_minimum_service": "Minimum service amount: {value} {currency}",
        "campaign_announcement_max_discount": "Maximum discount: {value} {currency}",
        "campaign_announcement_products": "Eligible products: {products}",
        "campaign_announcement_services": "Eligible services: {services}",
        "campaign_announcement_max_claims": "Maximum claims: {count}",
        "campaign_announcement_max_winners": "Maximum winners: {count}",
        "campaign_announcement_starts": "Starts: {date}",
        "campaign_announcement_ends": "Ends: {date}",
        "campaign_announcement_footer": "Open Campaigns in the bot to review the offer and its conditions.",
        "campaign_item": "🎯 <b>{name}</b>\n──────────────",
        "campaign_reward_percentage": "💸 Discount: <b>{value}%</b>",
        "campaign_reward_fixed": "💸 Discount: <b>{value} {currency}</b>",
        "campaign_max_discount": "Maximum discount: {value} {currency}",
        "campaign_minimum_orders": "📦 Minimum paid orders: {count}",
        "campaign_minimum_purchase": "🛒 Minimum purchase: {value} {currency}",
        "campaign_remaining": "🎟 Remaining claims: {count}",
        "campaign_claim_button": "🎁 Claim this offer",
        "campaign_claim_success": "🎉 <b>Campaign claimed successfully!</b>\nYour discount code: <code>{code}</code>\nSave this code. The discount will be applied only when your order meets the campaign requirements.",
        "campaign_claim_failed": "⚠️ We couldn't claim this campaign. You may not meet its requirements, or the offer may no longer be available. Please contact support if needed.",
        "btn_discount_campaigns": "🏷 Discount campaigns",
        "campaigns_menu_title": "🏷 <b>CAMPAIGNS & REWARDS</b>\nChoose a section below:",
        "btn_referrals": "🎁 Referrals",
        "btn_milestones": "🏆 Milestone rewards",
        "milestones_title": "🏆 <b>MILESTONE REWARDS</b>\n━━━━━━━━━━━━━━━━━━\n<i>Track your completed orders and progress toward rewards.</i>",
        "milestones_empty": "There are no active milestone campaigns or previous milestone rewards to show.",
        "milestone_item": "🎯 <b>{name}</b>\n──────────────",
        "milestone_progress": "📦 Completed orders: <b>{completed} / {required}</b>",
        "milestone_reward": "🎁 Reward: <b>{value} {currency}</b> ({reward_type})",
        "milestone_claim_status": "🏆 Reward status: {status}",
        "referrals_title": "\U0001f381 <b>REFERRAL REWARDS</b>\n\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\n<i>Invite friends and earn rewards when they complete eligible product orders.</i>",
        "referrals_empty": "There are no active referral campaigns right now. Please check back later.",
        "referral_campaign": "🏆 <b>{name}</b>\n──────────────",
        "referral_progress": "📊 <b>YOUR PROGRESS</b>",
        "referral_pending": "⏳ Pending referrals: {count}",
        "referral_qualified": "✅ Qualified referrals: {count}",
        "referral_target": "🎯 Required referrals: {count}",
        "referral_reward": "🎁 Reward: {value} {currency} ({reward_type})",
        "referral_eligible_products": "Eligible products: {products}",
        "referral_minimum_purchase": "Minimum qualifying order: {value} {currency}",
        "referral_max_winners": "Maximum winners: {count}",
        "referral_campaign_ends": "Campaign ends: {date}",
        "referral_invite_expires": "This invite link expires: {date}",
        "referral_claim": "🏆 Reward status: {status}",
        "referral_invite": "🔗 Get invite link",
        "referral_share": "📤 Share invite link",
"referral_link_ready": "Share this link with a friend. If they register through it and complete an eligible product order, it can count toward your reward:",
        "referral_error": "Unable to load referral information right now. Please try again later.",
        "referral_invite_error": "Unable to create your invite link. Please try again later.",
        "referral_reward_already_received": "You have already received the reward available for this referral campaign. You cannot refer additional customers through this campaign.",
        "btn_reviews": "⭐ Reviews",
        "btn_logs": "🧾 Bot Logs",
        "logs_description": "<b>LIVE STORE ACTIVITY</b>\n\nFollow Bro Code Store updates: completed orders, successful payments, delivery updates, and more. Customer identities and private information are never shared.\n",
        "btn_my_rewards": "🎁 My Rewards",
        "my_rewards_title": "🎁 <b>My Rewards</b>",
        "my_rewards_empty": "You do not have any allocated rewards yet.",
        "my_reward_item": "<b>{name}</b>\nType: {campaign_type} · Reward: {reward_type} ({value} {currency})\nClaim: {claim_status}\nDelivery: {delivery_status}",
        "my_reward_delivery_product": "Item: {product} × {quantity}",
        "my_reward_delivery_pending": "Your reward is awaiting manual delivery. We will notify you when it has been delivered.",
        "my_reward_delivery_reference": "Reference: {reference}",
        "my_reward_delivery_notes": "Notes: {notes}",
        "my_reward_delivery_details": "Delivery details:\n{details}",
        "btn_my_recipients": "🎁 My Recipients",
        "recipients_title": "🎁 <b>MY RECIPIENTS</b>\n━━━━━━━━━━━━━━━━━━\n{items}\n\nChoose a recipient to view or manage it.",
        "recipients_empty": "🎁 <b>MY RECIPIENTS</b>\nYou have not saved any recipients yet.",
        "recipient_add": "➕ Add Recipient",
        "recipient_label_prompt": "Enter a name for this recipient (up to 80 characters).",
        "recipient_phone_prompt": "Enter the recipient's phone number (required). Include the country code if available.",
        "recipient_phone_invalid": "Enter a valid number: +2519XXXXXXXX, 2519XXXXXXXX, or 09XXXXXXXX. For Safaricom, use +2517XXXXXXXX, 2517XXXXXXXX, or 07XXXXXXXX.",
        "recipient_network_detected": "Detected network: <b>{network}</b>.",
        "recipient_telegram_prompt": "Enter the recipient's Telegram username (optional). Include @ or send <code>-</code> to skip.",
        "recipient_telegram_invalid": "Enter a valid Telegram username (5–32 letters, numbers or underscores), or send <code>-</code> to skip.",
        "recipient_safaricom_prompt": "Enter the recipient's Safaricom phone number (optional), or send <code>-</code> to skip.",
        "recipient_invalid": "That input is not valid. Please check the format and try again.",
        "recipient_saved": "✅ Recipient saved successfully.",
        "recipient_limit_reached": "You can save up to 5 recipients. Delete one before adding another.",
        "recipients_not_found": "That recipient could not be found. Please refresh the list.",
        "recipient_detail": "🎁 <b>{label}</b>\n━━━━━━━━━━━━━━\n{details}",
        "recipient_edit": "✏️ Edit",
        "recipient_delete": "🗑 Delete",
        "recipient_delete_confirm": "Are you sure you want to delete <b>{label}</b>?",
        "recipient_confirm_delete": "Yes, delete",
        "recipient_cancel": "Cancel",
        "recipient_deleted": "✅ Recipient deleted.",
        "recipient_back": "Back to recipients",
        "btn_change_language": "🌐 Change language",
        "language_name": "English",
        "customer_phone_prompt": "Add your phone number to your profile. Share your own Telegram contact or type your number manually. You can skip this and add it later from Profile.",
        "profile_phone_prompt": "Share your own Telegram contact or type your phone number manually.",
        "customer_phone_invalid": "Enter a valid Ethiopian mobile number: +2519XXXXXXXX, 2519XXXXXXXX, or 09XXXXXXXX.",
        "customer_phone_contact_only": "Please share your own Telegram contact, or type your number manually.",
        "customer_phone_saved": "Your phone number has been saved to your profile.",
        "customer_phone_skipped": "No problem. You can add your phone number later from Profile.",
        "btn_share_phone": "Share my phone number",
        "btn_skip_phone": "Skip for now",
        "btn_update_phone": "Add / update phone number",
        "btn_crypto_addresses": "Crypto Addresses",
        "btn_edit_bep20": "Add / update USDT BEP20 address",
        "btn_edit_polygon": "Add / update Polygon address",
        "crypto_addresses_overview": "<b>YOUR CRYPTO ADDRESSES</b>\n\nBEP20: <code>{bep20}</code>\n\nPolygon: <code>{polygon}</code>\n\nThese addresses are saved to your customer profile only. No blockchain verification or crypto payments are performed.\n \n<tg-emoji emoji-id=\"5420323339723881652\">⚠️</tg-emoji> <b>CAUTION:</b> Make sure the addresses are correct and belong to you. Verify the network and address carefully. You may permanently lose your money if you use an incorrect address.",
        "crypto_bep20_prompt": "Enter your USDT-BEP20 (BNB Smart Chain) wallet address. It must start with 0x and contain 40 hexadecimal characters.",
        "crypto_polygon_prompt": "Enter your Polygon wallet address. It must start with 0x and contain 40 hexadecimal characters.",
        "crypto_address_invalid": "That address format is invalid. Enter an address starting with 0x followed by exactly 40 hexadecimal characters.",
        "crypto_address_saved": "Your crypto address has been saved to your profile.",
        "crypto_address_cancel": "Cancel",
        "profile_none": "not set",
        "pending_title": "⏳ <b>Pending payments</b>\n━━━━━━━━━━━━━━\nThese orders are waiting for payment 👇",
        "pending_empty": "🎉 You have no pending payments.",
        "profile": "👤 <b>YOUR BRO CODE PROFILE</b>\n━━━━━━━━━━━━━━━━━━\n🪪 <b>Account</b>\nName: {name}\nUsername: {username}\nTelegram ID: <code>{tid}</code>\n\n📅 <b>Membership</b>\nMember since: {since}\nLanguage: {language}\n\n📦 <b>ORDER SUMMARY</b>\nDelivered: {delivered}\nTotal orders: {total}\nPhone: {phone}",
        "support": (
            custom_emoji("support") + " <b>Customer Support</b>\n━━━━━━━━━━━━━━\n"
            + "We can help with products, cart and checkout problems, orders, payments, wallet deposits and transactions, campaigns, and rewards. Send only the details needed to investigate your issue.\n\n"
            + "<b>For product, cart, or order issues</b>\n"
            + "• Product or service name and quantity, if relevant.\n"
            + "• Your order number, if an order was created.\n"
            + "• A short description of the problem.\n\n"
            + "<b>For payment or wallet issues</b>\n"
            + "• Your order number or wallet deposit reference.\n"
            + "• The transaction reference, or the official CBE receipt link for a CBE bank-transfer deposit.\n"
            + "• A short explanation, such as a pending verification or balance discrepancy.\n\n"
            + "<b>For campaign or reward issues</b>\n"
            + "• The campaign name and relevant claim or referral status.\n"
            + "• A short explanation of what happened.\n\n"
            + "<b>Quick answers</b>\n"
            + "• <b>Paid but the order has not progressed?</b> Verification is usually instant for eligible payments up to {cap} ETB. Other payments may need manual review. Contact us with the order number and transaction reference.\n"
            + "• <b>Sent a different amount or paid twice?</b> Contact us with the order number and transaction reference. These cases are reviewed individually.\n"
            + "• <b>Wallet deposit not credited?</b> Deposits are added only after successful verification. Send the deposit reference or official CBE receipt link.\n"
            + "• <b>Payment made using another method?</b> Send the relevant transaction reference so our team can check it.\n\n"
            + "Please do not send passwords, PINs, one-time codes, or another person's private information. Do not send full bank messages when the transaction reference or official receipt link is sufficient.\n\n{contact}"
        ),
        "policies": (
            custom_emoji("document") + " <b>Our Policies</b>\n━━━━━━━━━━━━━━\n"
            + custom_emoji("digit_1") + " <b>Orders and checkout</b>\n"
            + "Review the items, quantities, and total before confirming checkout. An order is created when checkout succeeds. Track its status in My Orders. You can cancel an order only while its status is Pending Payment. Orders in other statuses cannot be cancelled through the bot. Contact Support if you need help.\n\n"
            + custom_emoji("digit_2") + " <b>Cart and availability</b>\n"
            + "Adding an item to your cart does not reserve stock or lock its price. Availability and prices may change before checkout, and stock is checked when you place the order. A successful checkout clears your cart. Cancelling an order does not automatically restore its items to the cart. If checkout fails, your cart remains unchanged.\n\n"
            + custom_emoji("digit_3") + " <b>Payments and verification</b>\n"
            + "Order payment methods include Telebirr, CBE Birr, CBE Bank Transfer, and Wallet for eligible orders. Follow the payment instructions and pay the exact amount shown. We process orders after payment verification. Some payments, including mismatched amounts or other exceptions, may require manual review. Pay pending orders before the displayed deadline.\n\n"
            + custom_emoji("digit_4") + " <b>Wallet</b>\n"
            + "Wallet deposits are supported through Telebirr and CBE Bank Transfer only. A CBE bank-transfer deposit must include the official CBE receipt link. Deposits are credited only after successful verification. Wallet payments are available for eligible orders when your balance is sufficient. Transactions appear in your wallet history. Wallet withdrawals are not supported.\n\n"
            + custom_emoji("digit_5") + " <b>Refunds</b>\n"
            + "Refund requests are reviewed against the order and verified payment. An approved refund is credited to the customer's wallet. Wrong-amount and duplicate payments are reviewed individually; a refund is not automatic. Contact Support with your order number and relevant transaction reference.\n\n"
            + custom_emoji("digit_6") + " <b>Delivery and cancellation</b>\n"
            + "Delivery or service completion depends on the product or service ordered and the order status. Track progress in My Orders. If there is a problem, contact Support with your order number. You can cancel an order only while its status is Pending Payment; orders in other statuses cannot be cancelled through the bot.\n\n"
            + custom_emoji("digit_7") + " <b>Campaigns</b>\n"
            + "Discount campaigns may require a minimum purchase, a minimum number of paid orders, or may set a maximum discount and a limited number of claims. Each campaign has its own active dates, eligibility rules, limits, and rewards. Read the campaign details before participating. Claims may be unavailable before the start date, after the end date, or when a campaign is inactive or its limits are reached. Registration alone does not qualify for referral rewards: the invited friend must register through the campaign link and complete a service listed as eligible. Ordinary airtime or data purchases count only when that service is listed as eligible.\n\n"
            + custom_emoji("digit_8") + " <b>Rewards</b>\n"
            + "Reward types and claim steps depend on the campaign. Some discounts use a reward code; other rewards may be wallet credit, an eligible add-on, or a physical gift. Referral and milestone rewards depend on meeting the campaign's qualification rules. Lucky-draw entry does not guarantee a prize. Check the reward status and any instructions shown in the bot. Physical gifts may require a separate delivery arrangement.\n\n"
            + custom_emoji("digit_9") + " <b>Privacy and support</b>\n"
            + "Your Telegram account identifies your customer account. Account, order, and transaction references are used to operate the service, verify payments, and respond to support requests. Share only the information needed for the issue. Never share passwords, PINs, one-time codes, or another person's private information. Contact Support if you need help understanding a policy or resolving an issue."
        ),
    },
    "am": {
        "choose_language": "🌐 Please choose your language\nቋንቋ ይምረጡ",
        "welcome": (
            custom_emoji("brand") + " <b>BROCODE STORE</b>\n"
            "<i>ፕሪሚየም ደንበኝነቶችና የዳታ ፓኬጆች — በፍጥነት።</i>\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            + custom_emoji("payments") + " ፈጣን የክፍያ ማረጋገጫ\n"
            + custom_emoji("welcome_wallet") + " ምቹ የአገር ውስጥ ክፍያዎች\n"
            + custom_emoji("welcome_gift") + " ዲጂታል ደንበኝነቶችና የዳታ ፓኬጆች\n\n"
            "ለመጀመር ከታች ያለውን ቁልፍ ይጫኑ " + custom_emoji("welcome_prompt")
        ),
        "menu_title": custom_emoji('brand') + " <b>ወደ BRO CODE እንኳን በደህና መጡ</b>\n━━━━━━━━━━━━━━━━━━\nዛሬ ምን ማድረግ ይፈልጋሉ? " + custom_emoji("welcome_prompt"),
        "btn_shop": "🛍 ሱቅ",
        "btn_cart": "🛒 ጋሪ",
        "btn_available_products": "የሚገኙ ምርቶች",
        "available_products_title": "<b>አሁን በክምችት ያሉ ምርቶች ({count})</b>",
        "available_products_empty": "በአሁኑ ጊዜ በክምችት ያሉ ምርቶች የሉም።",
        "available_products_price": "የአንዱ ዋጋ",
        "available_products_stock": "በክምችት ያለ ብዛት",
        "available_products_header": "<b>ምርት │ የአንዱ ዋጋ │ ብዛት</b>",
        "available_products_product": "ምርት",
        "btn_orders": "📦 ትዕዛዞቼ",
        "btn_language": "🌐 ቋንቋ",
        "btn_help": "❓ እገዛ",
        "btn_back": "⬅️ ተመለስ",
        "btn_go_to_shop": "ወደ መደብር",
        "btn_menu": "🏠 ዋና ዝርዝር",
        "btn_buy_now": "አሁን ይግዙ ➜",
        "btn_buy_myself": "ለራሴ መግዛት",
        "btn_gift_product": "ይህን ምርት በስጦታ መላክ",
        "btn_enter_recipient": "የተቀባዩን መረጃ ያስገቡ",
        "btn_add_to_cart": "🛒 ወደ ጋሪ ጨምር",
        "cart_item_added": "✅ <b>{name}</b> ወደ ጋሪዎ ተጨምሯል።",
        "cart_title": "🛒 <b>የእቃ ጋሪዎ</b>\n━━━━━━━━━━━━━━━━━━\n{items}\n\n<b>ድምር: {subtotal} {currency}</b>",
        "cart_empty": "🛒 <b>የእቃ ጋሪዎ ባዶ ነው።</b>\nከሱቁ ምርቶችን ይምረጡና ወደ ጋሪዎ ይጨምሩ።",
        "cart_item_missing": "ይህ የጋሪ እቃ አልተገኘም። ጋሪዎ ታድሷል።",
        "cart_stock_changed": "ያለው የክምችት ብዛት ተቀይሯል። እባክዎ ጋሪዎን ይመልከቱና እንደገና ይሞክሩ።",
        "cart_checkout_unavailable": "ጋሪዎን ማዘዝ አልተቻለም። ባዶ ሊሆን ወይም የክምችት ብዛት ሊቀየር ይችላል። እባክዎ ይመልከቱትና እንደገና ይሞክሩ።",
        "btn_checkout": "✅ ይዘዙ",
        "btn_apply_reward": "🎟 የሽልማት ኮድ ያስገቡ",
        "btn_change_reward": "🔄 ኮዱን ይቀይሩ",
        "btn_remove_reward": "✖ ኮዱን ያስወግዱ",
        "cart_reward_prompt": "🎟 <b>የሽልማት ኮድዎን ያስገቡ</b>\nኮዱን እንደ መልዕክት ይላኩ። ለማቋረጥ /cancel ይጠቀሙ።",
        "cart_reward_invalid": "❌ <b>የሽልማት ኮዱ አልተተገበረም</b>\n{message}\n\nሌላ ኮድ መሞከር ይችላሉ።",
        "reward_code_unavailable": "ይህ የሽልማት ኮድ ከአሁን በኋላ አይሰራም። እባክዎ ሌላ ኮድ ይሞክሩ።",
        "cart_reward_preview": (
            "🎟 <b>የሽልማት ኮድ ቅድመ እይታ</b>\n"
            "የመጀመሪያ ድምር: {subtotal} {currency}\n"
            "ቅናሽ የሚተገበርበት ድምር: {eligible} {currency}\n"
            "ቅናሽ: <b>−{discount} {currency}</b>\n"
            "የሚጠበቅ የመጨረሻ ድምር: <b>{total} {currency}</b>\n\n"
            "<i>ይህ ጊዜያዊ ቅድመ እይታ ነው። ኮዱና ቅናሹ በትዕዛዝ ጊዜ እንደገና ይረጋገጣሉ።</i>"
        ),
        "btn_remove": "🗑 አስወግድ",
        "btn_continue_shopping": "🛍 ግዢውን ቀጥል",
        "btn_view_cart": "🛒 ጋሪውን ይመልከቱ",
        "product_notification_new": (
            "{badge} <b>አዲስ ምርት</b>\n\n"
            "{icon} <b>{name}</b>\n{description}\n\n"
            + custom_emoji("money") + " <b>{price} {currency}</b>\n"
            + custom_emoji("quantity") + " {quantity} በክምችት ውስጥ አለ"
        ),
        "product_notification_back_in_stock": (
            "{badge} <b>እንደገና በክምችት ገብቷል</b>\n\n"
            "{icon} <b>{name}</b>\n{description}\n\n"
            + custom_emoji("money") + " <b>{price} {currency}</b>\n"
            + custom_emoji("quantity") + " {quantity} በክምችት ውስጥ አለ"
        ),
        "btn_order_now": "🛒 አሁን እዘዝ",
        "btn_confirm": "✅ ትዕዛዙን አረጋግጥ",
        "btn_cancel": "❌ ሰርዝ",
        "btn_cancel_order": "❌ ትዕዛዙን ሰርዝ",
        "btn_pay": "💳 አሁን ክፈል",
        "btn_change_method": "🔄 የክፍያ መንገድ ቀይር",
        "shop_title": custom_emoji('store') + " <b>BRO CODE STORE</b>\n━━━━━━━━━━━━━━━━━━\n<i>የሚፈልጉትን ዲጂታል አገልግሎት በቀላሉ ያግኙ።</i>\n\nለመጀመር ምድብ ይምረጡ 👇",
        "shop_empty": "ሱቁ አሁን ባዶ ነው። እባክዎ ቆይተው ይመለሱ።",
        "category_title": "{icon} <b>{name}</b>\n━━━━━━━━━━━━━━\n<i>{description}</i>\n\n<b>ምርቶችን ይመልከቱ</b>\nከታች አማራጭ ይምረጡ 👇",
        "category_empty": "እዚህ ገና ምንም የለም።",
        "product_card": "{icon} <b>{name}</b>\n━━━━━━━━━━━━━━━━━━\n{description}\n\n<blockquote>💰 <b>ዋጋ</b>\n<b>{price}</b></blockquote>\n📦 <b>የክምችት ሁኔታ</b>\n{availability}",
        "stock_available": "{quantity} በክምችት ውስጥ አለ",
        "stock_unavailable": "ከክምችት ውጭ ነው",
        "mobile_card_from_price": "ከ 50 ብር ጀምሮ",
        "mobile_card_stock_available": "{amount} ብር የእሴት ዋጋ ይገኛል",
        "mobile_card_edit_amount": "የእሴት ዋጋ ይቀይሩ",
        "mobile_card_amount_prompt": "የሞባይል ካርድ የእሴት ዋጋውን በሙሉ ብር ያስገቡ (minimum 50 ETB).",
        "mobile_card_amount_invalid": "እባክዎ 50 ብር ወይም ከዚያ በላይ የሆነ ሙሉ ቁጥር ያስገቡ።",
        "mobile_card_gift_unavailable": "የሞባይል ካርዶች እንደ ስጆታ ሊታዘዙ አይችሉም።",
        "mobile_card_face_value": "የእሴት ዋጋ",
        "mobile_card_selling_price": "የመሸጫ ዋጋ",
        "usdt_address_prompt_bep20": 'የUSDT-BEP20 አድራሻዎን ያስገቡ',
        "usdt_address_prompt_polygon": 'የUSDT-Polygon POS አድራሻዎን ያስገቡ',
        "usdt_address_switch_polygon": 'በምትኩ USDT-Polygon ያስፈልግዎታል?',
        "usdt_address_switch_bep20": 'በምትኩ USDT-BEP20 ያስፈልግዎታል?',
        "usdt_amount_prompt": "የUSDT መጠን ያስገቡ (ዝቅተኛው 1 USDT፣ እስከ 6 የአስርዮሽ አሃዞች)።",
        "usdt_budget_prompt": "የETB በጀትዎን እንደ ሙሉ ቁጥር ያስገቡ።",
        "usdt_amount_invalid": "ቢያንስ 1 የሆነ እና ከ6 የአስርዮሽ አሃዞች ያልበለጠ ትክክለኛ የUSDT መጠን ያስገቡ።",
        "usdt_budget_invalid": "የሙሉ ቁጥር የETB በጀት ያስገቡ።",
        "usdt_minimum_not_met": "በጀትዎ 1 USDT ለመግዛት በቂ አይደለም።",
        "usdt_stock_unavailable": "የተጠየቀው የUSDT መጠን ከሚገኘው ቀሪ ሂሳብ ይበልጣል።",
        "usdt_rate_label": "ተመን",
        "usdt_payable_label": "የሚከፈል",
        "usdt_amount_label": "የUSDT መጠን",
        "usdt_edit_amount": "የUSDT መጠን ያስተካክሉ",
        "usdt_mode_amount": "በምትኩ USDT ያስገቡ",
        "usdt_mode_budget": "በምትኩ የETB በጀት ያስገቡ",
        "usdt_amount_available": "{amount} USDT ይገኛል",
        "usdt_gift_unavailable": "የUSDT ምርቶች እንደ ስጦታ ሊታዘዙ አይችሉም።",
        "usdt_reward_unavailable": "የቅናሽ እና የሽልማት ኮዶች ለUSDT ምርቶች ጥቅም ላይ ሊውሉ አይችሉም።",
        "review_phone": "ስልክ",
        "review_value": "ዋጋ",
        "review_discount": "ቅናሽ",
        "stock_changed": "ይቅርታ፣ ይህ ምርት በተፈለገው መጠን አሁን አይገኝም። እባክዎ ወደ ሱቁ ተመልሰው የቅርብ ጊዜ ክምችትን ይመልከቱ።",
        "ask_field": "✍️ እባክዎ ይላኩ: <b>{label}</b>",
        "crypto_address_caution": "<tg-emoji emoji-id=\"5420323339723881652\">⚠️</tg-emoji> <b>ማስጠንቀቂያ፡</b> አድራሻዎቹ ትክክል መሆናቸውን እና የእርስዎ መሆናቸውን ያረጋግጡ። ኔትወርኩን እና አድራሻውን በጥንቃቄ ያረጋግጡ። የተሳሳተ አድራሻ ከተጠቀሙ ገንዘብዎን ለዘላለም ሊያጡ ይችላሉ።",
        "ask_field_optional": "✍️ እባክዎ ይላኩ: <b>{label}</b>\n(አማራጭ: ለመዝለል * ወይም # ይላኩ)",
        "field_invalid": "ይህ ትክክል አይመስልም። እባክዎ እንደገና ይሞክሩ።",
        "confirm_order": "🧾 <b>ትዕዛዝዎን ይከልሱ</b>\n\n{icon} <b>ምርት፡</b> {name}{details}\n\n<b>ጠቅላላ፡ {price} ETB</b>\n\n<i>ለመቀጠል ከታች ይንኩ።</i>",
        "order_created": custom_emoji('success') + " <b>ትዕዛዝዎ ተፈጥሯል</b>\n━━━━━━━━━━━━━━━━━━\nትዕዛዝ: <code>{order}</code>\n\nትዕዛዝዎ ለክፍያ ዝግጁ ነው።\nከታች የክፍያ መንገድ ይምረጡ 👇",
        "no_methods": "😕 ክፍያ ለጊዜው አይገኝም። እባክዎ ቆይተው ይሞክሩ።",
        "choose_method": "💳 ለትዕዛዝ <b>{order}</b> የክፍያ መንገድ ይምረጡ:",
        "send_text": "📝 እባክዎ የSMS ጽሑፉን (ወይም የግብይት ቁጥሩን) በመልእክት ይላኩ፣ በምስል አይደለም።",
        "session_expired": "ይህ ክፍለ ጊዜ አልፏል። እባክዎ ከዋናው ዝርዝር እንደገና ይጀምሩ።",
        "pay_title": custom_emoji('payments') + " <b>በ{method} ይክፈሉ</b>",
        "pay_order": "🧾 ትዕዛዝ:  <code>{order}</code>",
        "pay_item": "📦 እቃ:  {item}",
        "pay_amount": "💰 መጠን:  <b>{amount} ብር</b>",
        "pay_send": "📤 <b>በትክክል {amount} ብር ወደዚህ ይላኩ:</b>",
        "pay_name": "👤 {name}",
        "pay_steps": "📋 <b>እንዴት እንደሚከፍሉ</b>",
        "pay_step_open": "1️⃣ {app} ይክፈቱ",
        "pay_step_send": "2️⃣ {amount} ብር ከላይ ወዳለው {target} ይላኩ",
        "pay_step_paste": "3️⃣ ከባንኩ ({providers}) የደረሰዎትን SMS እዚህ ይለጥፉ",
        "pay_bank_transfer_note": "ከTelebirr ወደ CBE Bank ከከፈሉ፣ በ<b>FT</b> የሚጀምረውን የCBE Bank የግብይት ቁጥር ይጠቀሙ። በ<b>DL</b> የሚጀምረውን የTelebirr ቁጥር አይጠቀሙ። ሙሉውን የTelebirr SMS መለጠፍም ይችላሉ፤ የባንኩን ቁጥር እንለያለን።",
        "pay_important": custom_emoji('warning') + " <b>ማወቅ ያለብዎት</b>",
        "pay_rule_exact": "• ትክክለኛውን መጠን ይላኩ — የተለየ መጠን በሰው ማረጋገጫ ይታያል።",
        "pay_rule_once": "• እያንዳንዱ የግብይት ቁጥር አንድ ጊዜ ብቻ መጠቀም ይቻላል።",
        "pay_rule_auto": "• ማረጋገጫው በራስ-ሰር ሲሆን ብዙውን ጊዜ ወዲያውኑ ነው።",
        "pay_rule_manual": "• ከ{cap} ብር በላይ ክፍያዎች በቡድናችን ይረጋገጣሉ፤ ትንሽ ሊዘገይ ይችላል።",
        "pay_rule_hold": "• ይህ ትዕዛዝ ለ{minutes} ደቂቃ ይቆያል።",
        "pay_tip": "⚡ <i>ጠቃሚ ምክር: ከከፈሉ በኋላ ወዲያውኑ ሙሉውን SMS (ወይም የግብይት ቁጥሩን ብቻ) ይለጥፉ — ፈጣን ማረጋገጫ ያገኛሉ።</i>",
        "proof_verified": custom_emoji('success') + " <b>ክፍያዎ ተረጋግጧል!</b>\nትዕዛዝ <b>{order}</b> ተከፍሏል። እቃዎን እያዘጋጀን ነው።",
        "proof_pending": custom_emoji('pending') + " ተቀብያለሁ! የባንኩን የማረጋገጫ SMS እየጠበቅን ነው — ብዙውን ጊዜ ጥቂት ሰከንዶች ይወስዳል። ሲረጋገጥ እዚሁ እነግርዎታለሁ።",
        "proof_review": custom_emoji('pending') + " አመሰግናለሁ! የክፍያ መረጃዎ በቡድናችን እየታየ ነው። ትንሽ ሊዘገይ ይችላል። ውጤቱን እዚሁ እነግርዎታለሁ።",
        "proof_not_found": "🤔 በዚህ መልእክት ውስጥ የግብይት ቁጥር አላገኘሁም።\nእባክዎ ከባንኩ የደረሰዎትን <b>ሙሉ SMS</b> ይለጥፉ፣ ወይም የግብይት ቁጥሩን ብቻ ይላኩ።",
        "bank_ask_account": "🏦 እባክዎ የከፈሉበትን <b>የCBE አካውንት የመጨረሻ 4 አሃዞች</b> ይላኩ።",
        "bank_ask_name": "👤 አሁን በዚያ አካውንት ላይ ያለውን <b>ስም</b> ይላኩ (በCBE እንደሚታየው)።",
        "bank_bad_account": "እባክዎ ቢያንስ 4 አሃዞች ይላኩ።",
        "claim_conflict": "⚠️ የክፍያ ማረጋገጫዎን ማስገባት አልተቻለም። እባክዎ የትዕዛዝዎን ሁኔታ ያረጋግጡና እንደገና ይሞክሩ። ችግሩ ከቀጠለ ድጋፍን ያግኙ።",
        "order_cancel_conflict": "⚠️ ይህን ትዕዛዝ ከአሁን በኋላ መሰረዝ አይቻልም። እባክዎ የትዕዛዙን ሁኔታ ያድሱ።",
        "order_not_payable": "ይህ ትዕዛዝ ክፍያ መቀበል አይችልም ({status})።",
        "orders_title": "📦 <b>ትዕዛዞቼ</b>\n━━━━━━━━━━━━━━\nዝርዝሩን ለማየት ትዕዛዝ ይጫኑ 👇",
        "orders_empty": "እስካሁን ምንም ትዕዛዝ የለዎትም።",
        "order_detail": "🧾 <b>የትዕዛዝ ዝርዝር</b>\n━━━━━━━━━━━━━━━━━━\n🔖 ትዕዛዝ: <code>{order}</code>\n\n📦 <b>ምርቶች</b>\n{items}\n\n💰 <b>ጠቅላላ: {total} ብር</b>\n\n📍 <b>የትዕዛዝ ሂደት</b>\n{progress}\n\nየአሁኑ ሁኔታ: {status}",
        "order_cancelled": custom_emoji("status_cancelled") + " ትዕዛዝ {order} ተሰርዟል።",
        "error_generic": "😕 የሆነ ችግር ተፈጥሯል። እባክዎ ከጥቂት ጊዜ በኋላ ይሞክሩ።",
        "wallet_insufficient_balance": "💰 የዋሌት ቀሪ ሂሳብዎ ለዚህ ክፍያ በቂ አይደለም። እባክዎ ዋሌትዎን ይሙሉ ወይም ሌላ የክፍያ ዘዴ ይምረጡ።",
        "error_unreachable": "🔌 አሁን ከሱቅ ስርዓቱ ጋር መገናኘት አልቻልኩም። እባክዎ ትንሽ ቆይተው ይሞክሩ።",
        "flow_cancelled": "ተሰርዟል።",
        "help": (
            custom_emoji("help") + " <b>የBRO CODE መመሪያ</b>\n"
            "━━━━━━━━━━━━━━━━━━\n\n"
            + custom_emoji("profile") + " <b>መለያ</b>\n"
            "ቦቱን ይጀምሩና የቋንቋ ምርጫውን በማጠናቀቅ ይመዝገቡ። የመለያዎን መረጃ ለማየት Profile ይጠቀሙ።\n\n"
            + custom_emoji("store") + " <b>ምርቶችና ጋሪ</b>\n"
            "ምርቶችንና አገልግሎቶችን ያስሱ፣ ዝርዝራቸውን፣ ዋጋቸውንና መኖራቸውን ይመልከቱ። ወደ ጋሪ ይጨምሩ። ከክፍያ በፊት ጋሪዎን በመክፈት ብዛት መቀየር ወይም ምርቶችን ማስወገድ ይችላሉ።\n\n"
            + custom_emoji("products") + " <b>ትዕዛዞቼ</b>\n"
            "የትዕዛዝ ዝርዝርንና የክፍያ፣ የሂደትና የማድረስ ሁኔታን ይከታተሉ። ክፍያ የሚጠብቁ ትዕዛዞችን ለማግኘት Pending Payments ይጠቀሙ። ትዕዛዝ መሰረዝ የሚቻለው ሁኔታው Pending Payment ሲሆን ብቻ ነው። በሌሎች ሁኔታዎች ያሉ ትዕዛዞችን በቦቱ መሰረዝ አይቻልም። እገዛ ከፈለጉ Support ያነጋግሩ።\n\n"
            + custom_emoji("payments") + " <b>ክፍያዎች</b>\n"
            "የትዕዛዝ ክፍያ ዘዴዎች Telebirr፣ CBE Birr፣ CBE Bank Transfer እና ለብቁ ትዕዛዞች Wallet ናቸው። የተሰጠውን መመሪያ ይከተሉና ትክክለኛውን መጠን ይክፈሉ። ትዕዛዞች ክፍያ ከተረጋገጠ በኋላ ይከናወናሉ። አንዳንድ ክፍያዎች በእጅ ግምገማ ሊፈልጉ ይችላሉ።\n\n"
            + custom_emoji("welcome_wallet") + " <b>የኪስ ቦርሳ</b>\n"
            "ቀሪ ሂሳብዎንና የግብይት ታሪክዎን ይመልከቱ። በTelebirr ወይም CBE Bank Transfer ገንዘብ ማስገባት ይችላሉ። ለCBE Bank Transfer የCBE ኦፊሴላዊ የደረሰኝ ሊንክ ያስፈልጋል። ገንዘቡ የሚጨመረው ከተረጋገጠ በኋላ ብቻ ነው። ለብቁ ትዕዛዞች በቂ ቀሪ ሂሳብ ካለዎት በWallet መክፈል ይችላሉ። ከWallet ገንዘብ ማውጣት አይደገፍም።\n\n"
            + custom_emoji("featured") + " <b>ዘመቻዎችና ሽልማቶች</b>\n"
            "የቅናሽ ዘመቻዎችን፣ የሪፈራል ዘመቻዎችን፣ የደረጃ ሽልማቶችንና የዕጣ ዘመቻዎችን ይመልከቱ። እያንዳንዱ ዘመቻ የራሱ የብቁነት መስፈርቶች፣ ቀናት፣ ገደቦችና ሽልማቶች አሉት። ለሪፈራል ሽልማት ጓደኛዎ በዘመቻው የግብዣ ሊንክ መመዝገብና ብቁ ተብሎ የተዘረዘረ አገልግሎት ማጠናቀቅ አለበት። መመዝገብ ብቻውን በቂ አይደለም። የአየር ሰዓትና ዳታ ግዢዎችም የሚቆጠሩት አገልግሎቱ በዘመቻው ብቁ ተብሎ ከተዘረዘረ ብቻ ነው። የዘመቻውን ዝርዝርና የሽልማት ሁኔታዎን በቦቱ ይመልከቱ።\n\n"
            + custom_emoji("support") + " <b>ድጋፍ</b>\n"
            "ስለ ምርት፣ ጋሪ፣ ትዕዛዝ፣ ክፍያ፣ የኪስ ቦርሳ፣ ዘመቻ ወይም ሽልማት ችግር ካለ Support ይጠቀሙ። ተዛማጅ የትዕዛዝ ወይም የግብይት ማጣቀሻ ቁጥር ያካትቱ። የይለፍ ቃልና PIN አይላኩ።\n\n"
            + "<b>ግላዊነትና ፖሊሲዎች</b>\n"
            "የTelegram መለያዎ የደንበኛ መለያዎን ለመለየት ይጠቅማል። የመለያ፣ የትዕዛዝና የክፍያ ማጣቀሻዎች አገልግሎቱን ለማቅረብና የድጋፍ ጥያቄዎችን ለመመርመር ይጠቅማሉ። ስለ ክፍያ፣ መሰረዝ፣ ተመላሽ፣ ማድረስና ዘመቻ ደንቦች Policies ያንብቡ።\n\n"
            + "{support}"
        ),
        "support_line": "ሰው ያስፈልግዎታል? {contact} ን ያግኙ።",
        "support_none": "ሰው ያስፈልግዎታል? እባክዎ ድጋፍ ሰጪውን ያግኙ።",
        "n_paid": custom_emoji("status_paid") + " <b>ክፍያዎ ተረጋግጧል!</b> ትዕዛዝ <b>{order}</b> ተከፍሏል። እቃዎን እያዘጋጀን ነው።",
        "n_review": custom_emoji('pending') + " ትዕዛዝ <b>{order}</b>: ክፍያዎ በቡድናችን እየታየ ነው። ትንሽ ሊዘገይ ይችላል።",
        "n_rejected": "❌ የትዕዛዝ <b>{order}</b> ክፍያ ተቀባይነት አላገኘም። ትዕዛዙ ተሰርዟል፤ ለዚህ ትዕዛዝ የተያዘው እቃ ከክምችት ተለቋል። እቃውን አሁንም ከፈለጉ አዲስ ትዕዛዝ ያስገቡ ወይም ድጋፍ ሰጪውን ያግኙ።",
        "n_processing": custom_emoji('processing') + " ትዕዛዝ <b>{order}</b> በሂደት ላይ ነው።",
        "n_completed": custom_emoji('celebration') + " ትዕዛዝ <b>{order}</b> ተጠናቋል። Bro Code ን ስለመረጡ እናመሰግናለን!",
        "n_cancelled": custom_emoji("status_cancelled") + " ትዕዛዝ <b>{order}</b> ተሰርዟል።",
        "n_expired": custom_emoji("status_expired") + " ትዕዛዝ <b>{order}</b> ክፍያ በጊዜው ስላልደረሰ ጊዜው አልፏል። በማንኛውም ጊዜ አዲስ ትዕዛዝ ማዘዝ ይችላሉ።",
        "n_refunded": "↩️ ትዕዛዝ <b>{order}</b> ተመላሽ ተደርጓል።",
        "status_pending_payment": "ክፍያ በመጠበቅ ላይ",
        "status_payment_submitted": "ክፍያ በማረጋገጥ ላይ",
        "status_paid": custom_emoji("status_paid") + " ተከፍሏል",
        "status_processing": "በሂደት ላይ 🛠",
        "status_completed": custom_emoji("celebration") + " ተጠናቋል",
        "status_cancelled": custom_emoji("status_cancelled") + " ተሰርዟል",
        "status_expired": custom_emoji("status_expired") + " ጊዜው አልፏል",
        "status_refunded": "ተመላሽ ተደርጓል",
        "lang_set": "✅ ቋንቋ ወደ አማርኛ ተቀይሯል",
        "pick_option": "አንድ ይምረጡ 👇",
        "prog_payment": "ክፍያ",
        "prog_processing": "ሂደት",
        "prog_done": "ተጠናቋል",
        "btn_pending": "🟡 ያልተጠናቀቁ ክፍያዎች",
        "btn_profile": "👤 መገለጫዬ",
        "btn_wallet": "👛 የኪስ ቦርሳ",
        "wallet_coming_soon": "👛 <b>የኪስ ቦርሳ</b>\n━━━━━━━━━━━━━━\nየኪስ ቦርሳ አገልግሎት በቅርቡ ይጀምራል። ይጠብቁን!",

        "wallet_title": "👛 <b>የኪስ ቦርሳዬ</b>",
        "wallet_overview": "ያለዎት ቀሪ ሂሳብ: <b>{balance} {currency}</b>",
        "wallet_btn_deposit": "➕ ገንዘብ ያስገቡ",
        "wallet_btn_deposit_history": "🧾 የማስገቢያ ታሪክ",
        "wallet_btn_transactions": "📊 የግብይት ታሪክ",
        "wallet_btn_refresh": "🔄 ቀሪ ሂሳብ ያድሱ",
        "wallet_deposit_title": "➕ <b>ገንዘብ ያስገቡ</b>\nየማስገቢያ ዘዴ ይምረጡ:",
        "wallet_no_receiving_accounts": "ለዚህ ዘዴ ንቁ የመቀበያ ሂሳቦች የሉም። እባክዎ ቆይተው ይሞክሩ።",
        "wallet_deposit_amount_prompt": "ማስገባት የሚፈልጉትን የብር መጠን ያስገቡ:",
        "wallet_deposit_reference_prompt": "የግብይቱን ማጣቀሻ ቁጥር ያስገቡ (4–100 ቁምፊዎች):",
        "wallet_deposit_bank_transfer_reference_prompt": (
            "ለCBE Bank Transfer ገንዘብ ማስገቢያ፣ የCBE ኦፊሴላዊ የደረሰኝ "
            "ሊንክን ብቻ ይላኩ። የግብይት ቁጥር ወይም የደረሰኝ ጽሑፍ "
            "አይላኩ።\n\n"
            "የCBE ደረሰኝ ሊንኩን (HTTPS) ከታች ይለጥፉ:"
        ),
        "wallet_deposit_invalid_cbe_receipt_link": (
            "⚠️ ለCBE Bank Transfer ገንዘብ ማስገቢያ የCBE ኦፊሴላዊ HTTPS "
            "የደረሰኝ ሊንክን ብቻ ይላኩ።"
        ),
        "wallet_deposit_submitted": "✅ <b>የገንዘብ ማስገቢያ ጥያቄ ተልኳል</b>\nመጠን: <b>{amount} {currency}</b>\nሁኔታ: <b>{status}</b>\nገንዘቡ ከተረጋገጠ በኋላ ብቻ ቀሪ ሂሳብዎ ይጨምራል።",
        "wallet_deposit_invalid_amount": "⚠️ ከዜሮ በላይ የሆነ ትክክለኛ መጠን ያስገቡ። ከ2 የአስርዮሽ ቦታዎች በላይ አይጠቀሙ።",
        "wallet_deposit_invalid_reference": "⚠️ ማጣቀሻው ከ4–100 ቁምፊዎች መሆን አለበት። እንደገና ያስገቡ።",
        "wallet_deposits_title": "🧾 <b>የገንዘብ ማስገቢያ ታሪክ</b>",
        "wallet_transactions_title": "📊 <b>የኪስ ቦርሳ ግብይቶች</b>",
        "wallet_deposits_empty": "እስካሁን ገንዘብ አላስገቡም።",
        "wallet_transactions_empty": "እስካሁን የኪስ ቦርሳ ግብይት የለም።",
        "wallet_deposit_item": "💳 <b>{amount} {currency}</b> — {status}\nማጣቀሻ: <code>{reference}</code>\nቀን: {date}",
        "wallet_transaction_item": "• <b>{type}</b>: {amount} {currency}\nከግብይቱ በኋላ ያለ ሂሳብ: {balance} {currency}\nቀን: {date}",
        "wallet_status_pending": "ማረጋገጫ በመጠበቅ ላይ",
        "wallet_status_needs_review": "በግምገማ ላይ",
        "wallet_status_verified": "ተረጋግጧል",
        "wallet_status_rejected": "ውድቅ ተደርጓል",
        "wallet_cancelled": "የኪስ ቦርሳ ሂደቱ ተሰርዟል።",
        "personal_gift_assigned_notification": "🎁 <b>የግል ስጦታ ተሰጥቶዎታል!</b>\nዘመቻ: <b>{campaign_name}</b>\nሽልማት: <b>{reward_value} {currency}</b> ({reward_type})\nእቃ: {product_name}",
        "reward_delivery_completed_notification": "✅ <b>ሽልማትዎ ተላልፏል!</b>\nዘመቻ: <b>{campaign_name}</b>\nእቃ: {product_name}\nየማድረሻ መረጃውን በ<b>Profile → My Rewards</b> ይመልከቱ።",
        "milestone_reward_wallet_notification": "\U0001f389 <b>የደረጃ ሽልማትዎ ገቢ ተደርጓል!</b>\nዘመቻ፡ <b>{campaign_name}</b>\nሽልማት፡ {reward_value} {currency}\nበ<b>መገለጫ \u2192 የእኔ ሽልማቶች</b> ውስጥ ይመልከቱት።",
        "milestone_reward_delivery_notification": "\U0001f389 <b>የደረጃ ሽልማትዎ ተሰጥቷል!</b>\nዘመቻ፡ <b>{campaign_name}</b>\nምርት፡ {product_name}\nማድረስ በሂደት ላይ ነው። በ<b>መገለጫ \u2192 የእኔ ሽልማቶች</b> ውስጥ ይከታተሉት።",
        "referral_reward_wallet_notification": "የሪፈራል ሽልማትዎ በዋሌትዎ ተጨምሯል።\nዘመቻ: <b>{campaign_name}</b>\nሽልማት: {reward_value} {currency}\nዝርዝሩን በProfile → My Rewards ይመልከቱ።",
        "referral_reward_delivery_notification": "የሪፈራል ሽልማትዎ ተረጋግጧል።\nዘመቻ: <b>{campaign_name}</b>\nሽልማት: {reward_value} {currency}\nየማድረሻ ሂደቱ በመጠባበቅ ላይ ነው። ሁኔታውን በProfile → My Rewards ይከታተሉ።",
        "wallet_deposit_verified_notification": "✅ <b>የኪስ ቦርሳ ገንዘብ ገቢ ተረጋግጧል!</b>\nመጠን: <b>{amount} {currency}</b>\nዘዴ: {method}\nማጣቀሻ: <code>{reference}</code>\nገንዘቡ ወደ ኪስ ቦርሳዎ ገቢ ተደርጓል።",
        "wallet_deposit_rejected_notification": "❌ <b>የኪስ ቦርሳ ገንዘብ ገቢ አልተፈቀደም</b>\nመጠን: <b>{amount} {currency}</b>\nዘዴ: {method}\nማጣቀሻ: <code>{reference}</code>\nእርዳታ ከፈለጉ ድጋፍን ያነጋግሩ።",
        "wallet_transaction_debited_notification": "💳 <b>የኪስ ቦርሳ ክፍያ ተፈጽሟል</b>\nየተቀነሰ: <b>{amount} {currency}</b>\nቀሪ ሂሳብ: <b>{balance} {currency}</b>",
        "wallet_transaction_refunded_notification": "↩️ <b>የኪስ ቦርሳ ተመላሽ ገንዘብ ደርሷል</b>\nየተጨመረ: <b>{amount} {currency}</b>\nአዲስ ቀሪ ሂሳብ: <b>{balance} {currency}</b>",
        "wallet_deposit_admin_approved_notification": "✅ <b>የኪስ ቦርሳ ገንዘብ ገቢ በአስተዳዳሪ ተፈቅዷል</b>\nደንበኛ: {customer}\nቴሌግራም: <code>{telegram_id}</code>\nመጠን: <b>{amount} {currency}</b>\nዘዴ: {method}\nማጣቀሻ: <code>{reference}</code>\nማረጋገጫ: {verification}",
        "wallet_payment_success": "✅ <b>በኪስ ቦርሳ ክፍያ ተሳክቷል!</b>\nትዕዛዝ: <b>{order}</b>\nመጠን: <b>{amount} {currency}</b>",
        "wallet_payment_insufficient": "⚠️ በኪስ ቦርሳዎ ያለው ቀሪ ሂሳብ በቂ አይደለም። ገንዘብ ያስገቡ ወይም ሌላ የክፍያ ዘዴ ይምረጡ።",
        "btn_support": "💬 ድጋፍ",
        "btn_policies": "📜 ፖሊሲዎች",
        "subscription_required": "Bro Code Storeን ለመጠቀም ከታች ያሉትን ሁለቱን ቻናሎች እና የቀጥታ የመደብር እንቅስቃሴ ቡድን ይቀላቀሉ፣ ከዚያ አባልነትን ያረጋግጡ የሚለውን ይንኩ።",
        "subscription_check_failed": "አባልነትዎን ማረጋገጥ አልቻልንም። እባክዎ የኢንተርኔት ግንኙነትዎን ያረጋግጡ እና እንደገና ይሞክሩ።",
        "subscription_verify": "ተቀላቅያለሁ - አረጋግጥ",
        "subscription_join_channel1": "የቅናሽ ቻናሎችን ይቀላቀሉ",
        "subscription_join_channel2": "Brocode Servicesን ይቀላቀሉ",
        "subscription_join_channel3": "የBro Code Store ቡድንን ይቀላቀሉ",
        "btn_channel": "📣 ቻናሎች",
        "btn_campaigns": "🏷 የቅናሽ ዘመቻዎች",
        "campaigns_title": custom_emoji('featured') + " <b>ልዩ ቅናሾች</b>\n━━━━━━━━━━━━━━━━━━\n<i>ያሉትን ቅናሾች ያስሱ እና ቅናሹን ይጠቀሙ።</i>",
        "campaigns_empty": "በአሁኑ ጊዜ ምንም ንቁ የቅናሽ ዘመቻዎች የሉም። እባክዎ ቆይተው እንደገና ይመልከቱ።",
        "campaign_announcement_title": "\U0001f4e2 <b>አዲስ ዘመቻ</b>",
        "campaign_announcement_type_discount": "የዘመቻው አይነት፡ ቅናሽ",
        "campaign_announcement_type_personal_gift": "የዘመቻው አይነት፡ የግል ስጦታ",
        "campaign_announcement_type_referral": "የዘመቻው አይነት፡ ሪፈራል",
        "campaign_announcement_type_milestone": "የዘመቻው አይነት፡ የደረጃ ሽልማት",
        "campaign_announcement_type_lucky_draw": "የዘመቻው አይነት፡ እጣ",
        "campaign_announcement_reward": "ሽልማት፡ <b>{reward_type}</b>",
        "campaign_announcement_reward_quantity": "ብዛት፡ {count}",
        "campaign_announcement_reward_percentage": "ቅናሽ",
        "campaign_announcement_reward_fixed_amount": "ቋሚ ቅናሽ",
        "campaign_announcement_reward_store_credit": "የቦርሳ ክሬዲት",
        "campaign_announcement_reward_free_addon": "ነጻ ተጨማሪ",
        "campaign_announcement_reward_physical_gift": "አካላዊ ስጦታ",
        "campaign_announcement_reward_draw_entry": "የእጣ መግቢያ",
        "campaign_announcement_requirements": "<b>የተሳትፎ መስፈርቶች እና ገደቦች፡</b>",
        "campaign_announcement_minimum_orders": "ዝቅተኛ የተከፈለባቸው ትዕዛዞች፡ {count}",
        "campaign_announcement_referrals": "የሚያስፈልጉ ብቁ ሪፈራሎች፡ {count}",
        "campaign_announcement_minimum_purchase": "ዝቅተኛ ግዢ፡ {value} {currency}",
        "campaign_announcement_minimum_qualifying": "ዝቅተኛ ብቁ ትዕዛዝ፡ {value} {currency}",
        "campaign_announcement_minimum_service": "ዝቅተኛ የአገልግሎት መጠን፡ {value} {currency}",
        "campaign_announcement_max_discount": "ከፍተኛ ቅናሽ፡ {value} {currency}",
        "campaign_announcement_products": "ብቁ ምርቶች፡ {products}",
        "campaign_announcement_services": "ብቁ አገልግሎቶች፡ {services}",
        "campaign_announcement_max_claims": "ከፍተኛ ጥያቄዎች፡ {count}",
        "campaign_announcement_max_winners": "ከፍተኛ አሸናፊዎች፡ {count}",
        "campaign_announcement_starts": "ይጀምራል፡ {date}",
        "campaign_announcement_ends": "ያበቃል፡ {date}",
        "campaign_announcement_footer": "ቅናሹን እና ሁኔታዎቹን ለመገምገም በቦቱ ውስጥ ዘመቻዎችን (Campaigns) ይክፈቱ።",
        "campaign_item": "🎯 <b>{name}</b>\n──────────────",
        "campaign_reward_percentage": "💸 ቅናሽ፡ <b>{value}%</b>",
        "campaign_reward_fixed": "💸 ቅናሽ፡ <b>{value} {currency}</b>",
        "campaign_max_discount": "ከፍተኛ ቅናሽ፡ {value} {currency}",
        "campaign_minimum_orders": "📦 ዝቅተኛ የተከፈለባቸው ትዕዛዞች፡ {count}",
        "campaign_minimum_purchase": "🛒 ዝቅተኛ ግዢ፡ {value} {currency}",
        "campaign_remaining": "🎟 የቀሩ ጥያቄዎች፡ {count}",
        "campaign_claim_button": "🎁 ይህንን ቅናሽ ይጠቀሙ",
        "campaign_claim_success": "🎉 <b>ዘመቻው በተሳካ ሁኔታ ተወስዷል!</b>\nየቅናሽ ኮድዎ፡ <code>{code}</code>\nይህንን ኮድ ያስቀምጡ። ትዕዛዝዎ የዘመቻውን መስፈርቶች ሲያሟላ ብቻ ቅናሹ ተግባራዊ ይሆናል።",
        "campaign_claim_failed": "⚠️ ይህንን ዘመቻ ማስመዝገብ አልቻልንም። መስፈርቶቹን ላያሟሉ ይችላሉ፣ ወይም ቅናሹ ከእንግዲህ ላይገኝ ይችላል። አስፈላጊ ከሆነ ድጋፍን ያነጋግሩ።",
        "btn_discount_campaigns": "🏷 የቅናሽ ዘመቻዎች",
        "campaigns_menu_title": "🏷 <b>ዘመቻዎች እና ሽልማቶች</b>\nከታች ያለውን ክፍል ይምረጡ፡",
        "btn_referrals": "🎁 የሪፈራል ሽልማቶች",
        "btn_milestones": "🏆 የደረጃ ሽልማቶች",
        "milestones_title": "🏆 <b>የደረጃ ሽልማቶች</b>\n━━━━━━━━━━━━━━━━━━\n<i>የተጠናቀቁ ትዕዛዞችዎንና ወደ ሽልማት ያለዎትን እድገት ይከታተሉ።</i>",
        "milestones_empty": "በአሁኑ ጊዜ ንቁ የደረጃ ዘመቻዎች ወይም የቀድሞ ሽልማቶች የሉም።",
        "milestone_item": "🎯 <b>{name}</b>\n──────────────",
        "milestone_progress": "📦 የተጠናቀቁ ትዕዛዞች: <b>{completed} / {required}</b>",
        "milestone_reward": "🎁 ሽልማት: <b>{value} {currency}</b> ({reward_type})",
        "milestone_claim_status": "🏆 የሽልማት ሁኔታ: {status}",
        "referrals_title": "\U0001f381 <b> የሪፈራል ሽልማቶች </b>\n\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\n<i>\u1313\u12f0\u129e\u127d\u12ce\u1295 \u12ed\u130b\u1265\u12d9\u1293 \u1270\u1308\u1262 \u121d\u122d\u1275 \u1232\u1308\u12d9 \u123d\u120d\u121b\u1275 \u12eb\u130d\u1299\u1362</i>",
        "referrals_empty": "በአሁኑ ጊዜ ንቁ የሪፈራል ዘመቻ የለም። እባክዎ ቆይተው ይመለሱ።",
        "referral_campaign": "🏆 <b>{name}</b>\n──────────────",
        "referral_progress": "📊 <b>የእርስዎ እድገት</b>",
        "referral_pending": "⏳ በመጠባበቅ ላይ ያሉ: {count}",
        "referral_qualified": "✅ የተሟሉ ሪፈራሎች: {count}",
        "referral_target": "🎯 የሚያስፈልጉ ሪፈራሎች: {count}",
        "referral_reward": "🎁 ሽልማት: {value} {currency} ({reward_type})",
        "referral_eligible_products": "ብቁ ምርቶች: {products}",
        "referral_minimum_purchase": "ዝቅተኛ ብቁ ትዕዛዝ: {value} {currency}",
        "referral_max_winners": "ከፍተኛ አሸናፊዎች: {count}",
        "referral_campaign_ends": "ዘመቻው የሚያበቃው: {date}",
        "referral_invite_expires": "የግብዣ አገናኙ የሚያበቃው: {date}",
        "referral_claim": "🏆 የሽልማት ሁኔታ: {status}",
        "referral_invite": "🔗 የግብዣ ሊንክ ያግኙ",
        "referral_share": "📤 የግብዣ ሊንኩን ያጋሩ",
"referral_link_ready": "ይህን ሊንክ ለጓደኛዎ ያጋሩ። በዚህ ሊንክ ከተመዘገበና ተገቢ ምርት ገዝቶ ትዕዛዙ ከተጠናቀቀ ሪፈራሉ ሊቆጠር ይችላል።",
        "referral_error": "የሪፈራል መረጃን አሁን ማግኘት አልተቻለም። እባክዎ ቆይተው ይሞክሩ።",
        "referral_invite_error": "የግብዣ ሊንክ መፍጠር አልተቻለም። እባክዎ እንደገና ይሞክሩ።",
        "referral_reward_already_received": "በዚህ የሪፈራል ዘመባቻ የሚገኘውን ሽልማት አስቀድመው ተቀብለዋል። በዚህ ዘመባቻ ተጨማሪ ደንበኞችን መጋበዝ አይችሉም።",
        "btn_reviews": "⭐ አስተያየቶች",
        "btn_logs": "🧾 የቦት መዝገብ",
        "logs_description": "<b>ቀጥታ የመደብር እንቅስቃሴ</b>\n\nየBro Code Store ዝማኔዎችን ይከታተሉ፡ የተጠናቀቁ ትዕዛዞች፣ የተሳኩ ክፍያዎች፣ የማድረስ ዝማኔዎች እና ሌሎችም። የደንበኞች ማንነት እና የግል መረጃ በፍጹም አይጋራም።\n",
        "btn_my_rewards": "🎁 ሽልማቶቼ",
        "my_rewards_title": "🎁 <b>ሽልማቶቼ</b>",
        "my_rewards_empty": "እስካሁን የተመደበልዎት ሽልማት የለም።",
        "my_reward_item": "<b>{name}</b>\nዓይነት: {campaign_type} · ሽልማት: {reward_type} ({value} {currency})\nጥያቄ: {claim_status}\nማድረስ: {delivery_status}",
        "my_reward_delivery_product": "እቃ: {product} × {quantity}",
        "my_reward_delivery_pending": "ሽልማትዎ በእጅ እስኪደርስ በመጠባበቅ ላይ ነው። ሲደርስዎት ማሳወቂያ እንልክልዎታለን።",
        "my_reward_delivery_reference": "ማጣቀሻ: {reference}",
        "my_reward_delivery_notes": "ማስታወሻ: {notes}",
        "my_reward_delivery_details": "የማድረሻ ዝርዝሮች:\n{details}",
        "btn_my_recipients": "🎁 የእኔ ተቀባዮች",
        "recipients_title": "🎁 <b>የእኔ ተቀባዮች</b>\n━━━━━━━━━━━━━━━━━━\n{items}\n\nለማየት ወይም ለማስተዳደር ተቀባይ ይምረጡ።",
        "recipients_empty": "🎁 <b>የእኔ ተቀባዮች</b>\nእስካሁን ምንም ተቀባይ አላስቀመጡም።",
        "recipient_add": "➕ ተቀባይ ጨምር",
        "recipient_label_prompt": "ለዚህ ተቀባይ ስም ያስገቡ (እስከ 80 ቁምፊዎች)።",
        "recipient_phone_prompt": "የተቀባዩን ስልክ ቁጥር ያስገቡ (አስፈላጊ)። ከቻሉ የአገር መለያ ኮድን ያካትቱ።",
        "recipient_phone_invalid": "ትክክለኛ ቁጥር ያስገቡ፦ +2519XXXXXXXX፣ 2519XXXXXXXX ወይም 09XXXXXXXX። ለሳፋሪኮም፦ +2517XXXXXXXX፣ 2517XXXXXXXX ወይም 07XXXXXXXX።",
        "recipient_network_detected": "\u12e8\u1270\u1218\u1208\u12b0\u12cd \u1294\u1275\u12c8\u122d\u12ad\u1366 <b>{network}</b>\u1362",
        "recipient_telegram_prompt": "የተቀባዩን የTelegram የተጠቃሚ ስም ያስገቡ (አማራጭ)። @ ያካትቱ ወይም ለመዝለል <code>-</code> ይላኩ።",
        "recipient_telegram_invalid": "ትክክለኛ የTelegram የተጠቃሚ ስም ያስገቡ ወይም <code>-</code> ይላኩ።",
        "recipient_safaricom_prompt": "የተቀባዩን የSafaricom ስልክ ቁጥር ያስገቡ (አማራጭ)፤ ለመዝለል <code>-</code> ይላኩ።",
        "recipient_invalid": "ያስገቡት መረጃ ትክክል አይደለም። እባክዎ ቅርጹን ያረጋግጡና እንደገና ይሞክሩ።",
        "recipient_saved": "✅ ተቀባዩ በተሳካ ሁኔታ ተቀምጧል።",
        "recipient_limit_reached": "እስከ 5 ተቀባዮችን ማስቀመጥ ይችላሉ። ሌላ ከማከልዎ በፊት አንዱን ይሰርዙ።",
        "recipients_not_found": "ይህ ተቀባይ አልተገኘም። እባክዎ ዝርዝሩን ያድሱ።",
        "recipient_detail": "🎁 <b>{label}</b>\n━━━━━━━━━━━━━━\n{details}",
        "recipient_edit": "✏️ አስተካክል",
        "recipient_delete": "🗑 ሰርዝ",
        "recipient_delete_confirm": "<b>{label}</b> መሰረዝ ይፈልጋሉ?",
        "recipient_confirm_delete": "አዎ፣ ሰርዝ",
        "recipient_cancel": "ይቅር",
        "recipient_deleted": "✅ ተቀባዩ ተሰርዟል።",
        "recipient_back": "ወደ ተቀባዮች ተመለስ",
        "btn_change_language": "🌐 ቋንቋ ቀይር",
        "language_name": "አማርኛ",
        "customer_phone_prompt": "ስልክ ቁጥርዎን ወደ መገለጫዎ ያክሉ። የራስዎን የቴሌግራም እውቂያ ያጋሩ ወይም ቁጥርዎን በእጅ ያስገቡ። ይህን እርምጃ መዝለልና በኋላ ከመገለጫዎ (Profile) ማከል ይችላሉ።",
        "profile_phone_prompt": "የራስዎን የቴሌግራም እውቂያ ያጋሩ ወይም ስልክ ቁጥርዎን በእጅ ያስገቡ።",
        "customer_phone_invalid": "እባክዎ ትክክለኛ የኢትዮጵያ ሞባይል ቁጥር ያስገቡ (+2519XXXXXXXX፣ 2519XXXXXXXX ወይም 09XXXXXXXX)።",
        "customer_phone_contact_only": "እባክዎ የራስዎን የቴሌግራም እውቂያ ያጋሩ ወይም ቁጥርዎን በእጅ ያስገቡ።",
        "customer_phone_saved": "ስልክ ቁጥርዎ በመገለጫዎ ላይ ተቀምጧል።",
        "customer_phone_skipped": "ችግር የለም። ስልክ ቁጥርዎን በኋላ ከመገለጫ (Profile) ማከል ይችላሉ።",
        "btn_share_phone": "📱 ስልክ ቁጥሬን አጋራ",
        "btn_skip_phone": "ለአሁኑ ዝለል",
        "btn_update_phone": "📱 ስልክ ቁጥር ያክሉ / ያዘምኑ",
        "btn_crypto_addresses": "የክሪፕቶ አድራሻዎች",
        "btn_edit_bep20": "የ USDT-BEP20 አድራሻ ያክሉ / ያዘምኑ",
        "btn_edit_polygon": "የ USDT-Polygon POS አድራሻ ያክሉ / ያዘምኑ",
        "crypto_addresses_overview": "<b>የእርስዎ የክሪፕቶ አድራሻዎች</b>\n\nUSDT-BEP20: <code>{bep20}</code>\n\nPolygon: <code>{polygon}</code>\n\nእነዚህ አድራሻዎች በደንበኛ መገለጫዎ ላይ ብቻ ይቀመጣሉ። ምንም የብሎክቼይን ማረጋገጫ ወይም የክሪፕቶ ክፍያ አይከናወንም።\n \n<tg-emoji emoji-id=\"5420323339723881652\">⚠️</tg-emoji> <b>ማስጠንቀቂያ፡</b> አድራሻዎቹ ትክክል መሆናቸውን እና የእርስዎ መሆናቸውን ያረጋግጡ። ኔትወርኩን እና አድራሻውን በጥንቃቄ ያረጋግጡ። የተሳሳተ አድራሻ ከተጠቀሙ ገንዘብዎን ለዘላለም ሊያጡ ይችላሉ።",
        "crypto_bep20_prompt": "የUSDT-BEP20 (BNB Smart Chain) ቦርሳ አድራሻዎን ያስገቡ። በ0x መጀመር እና 40 ሄክሳዴሲማል ቁምፊዎችን መያዝ አለበት።",
        "crypto_polygon_prompt": "የPolygon ቦርሳ አድራሻዎን ያስገቡ። በ0x መጀመር እና 40 ሄክሳዴሲማል ቁምፊዎችን መያዝ አለበት።",
        "crypto_address_invalid": "የአድራሻው ቅርጸት ልክ አይደለም። በ0x የሚጀምር እና በትክክል 40 ሄክሳዴሲማል ቁምፊዎችን የሚከተል አድራሻ ያስገቡ።",
        "crypto_address_saved": "የክሪፕቶ አድራሻዎ በመገለጫዎ ላይ ተቀምጧል።",
        "crypto_address_cancel": "ሰርዝ",
        "profile_none": "አልተዘጋጀም",
        "pending_title": "⏳ <b>ያልተጠናቀቁ ክፍያዎች</b>\n━━━━━━━━━━━━━━\nክፍያ የሚጠብቁ ትዕዛዞች 👇",
        "pending_empty": "🎉 ምንም ያልተጠናቀቀ ክፍያ የለዎትም።",
        "profile": "👤 <b>መገለጫዎ</b>\n━━━━━━━━━━━━━━\n🪪 ስም: {name}\n🔗 የተጠቃሚ ስም: {username}\n🆔 መለያ: <code>{tid}</code>\n📅 አባል ከ: {since}\n✅ የደረሱ ትዕዛዞች: {delivered}\n📦 ጠቅላላ ትዕዛዞች: {total}\n🌐 ቋንቋ: {language}\n\u1235\u120d\u12ad: {phone}",
        "support": (
            custom_emoji("support") + " <b>የደንበኞች ድጋፍ</b>\n━━━━━━━━━━━━━━\n"
            + "ስለ ምርቶች፣ ጋሪና ክፍያ ማጠናቀቅ፣ ትዕዛዞች፣ ክፍያዎች፣ የኪስ ቦርሳ ገንዘብ ማስገባትና ግብይቶች፣ ዘመቻዎችና ሽልማቶች እገዛ እንሰጣለን። ችግርዎን ለመመርመር የሚያስፈልገውን መረጃ ብቻ ይላኩ።\n\n"
            + "<b>ስለ ምርት፣ ጋሪ ወይም ትዕዛዝ</b>\n"
            + "• አስፈላጊ ከሆነ የምርቱን ወይም የአገልግሎቱን ስምና ብዛት ይግለጹ።\n"
            + "• ትዕዛዝ ከተፈጠረ የትዕዛዝ ቁጥሩን ይላኩ።\n"
            + "• ችግሩን በአጭሩ ያብራሩ።\n\n"
            + "<b>ስለ ክፍያ ወይም የኪስ ቦርሳ</b>\n"
            + "• የትዕዛዝ ቁጥርዎን ወይም የገንዘብ ማስገቢያ ማጣቀሻ ቁጥርዎን ይላኩ።\n"
            + "• የግብይት ቁጥሩን ወይም ለCBE Bank Transfer የCBE ኦፊሴላዊ የደረሰኝ ሊንክን ይላኩ።\n"
            + "• እንደ የክፍያ ማረጋገጫ መዘግየት ወይም የቀሪ ሂሳብ ልዩነት ያለውን ችግር ያብራሩ።\n\n"
            + "<b>ስለ ዘመቻ ወይም ሽልማት</b>\n"
            + "• የዘመቻውን ስምና ተዛማጅ የሽልማት ወይም የሪፈራል ሁኔታ ይግለጹ።\n"
            + "• የተፈጠረውን ችግር በአጭሩ ያብራሩ።\n\n"
            + "<b>ፈጣን መልሶች</b>\n"
            + "• <b>ከፍያለሁ ግን ትዕዛዜ አልተንቀሳቀሰም?</b> እስከ {cap} ብር የሚደርሱ ብቁ ክፍያዎች ብዙውን ጊዜ ወዲያውኑ ይረጋገጣሉ። ሌሎች ክፍያዎች በእጅ ግምገማ ሊፈልጉ ይችላሉ። የትዕዛዝ ቁጥርዎንና የግብይት ቁጥሩን ይላኩ።\n"
            + "• <b>የተለየ መጠን ከፍያለሁ ወይም ሁለት ጊዜ ከፍያለሁ?</b> የትዕዛዝ ቁጥርዎንና የግብይት ቁጥሩን ይዘው ያነጋግሩን። እያንዳንዱን ጉዳይ ለይተን እንመረምራለን።\n"
            + "• <b>የኪስ ቦርሳ ገንዘብ አልተጨመረም?</b> ገንዘብ የሚጨመረው ከተረጋገጠ በኋላ ብቻ ነው። የማስገቢያ ማጣቀሻ ቁጥሩን ወይም ኦፊሴላዊውን የCBE ደረሰኝ ሊንክ ይላኩ።\n"
            + "• <b>በሌላ የክፍያ ዘዴ ከፍያለሁ?</b> ቡድናችን እንዲመረምር ተዛማጅ የግብይት ቁጥሩን ይላኩ።\n\n"
            + "እባክዎ የይለፍ ቃል፣ PIN፣ የአንድ ጊዜ ማረጋገጫ ኮድ ወይም የሌላ ሰው የግል መረጃ አይላኩ። የግብይት ቁጥሩ ወይም ኦፊሴላዊው የደረሰኝ ሊንክ በቂ ሲሆን ሙሉ የባንክ SMS አይላኩ።\n\n{contact}"
        ),
        "policies": (
            custom_emoji("document") + " <b>የእኛ ፖሊሲዎች</b>\n━━━━━━━━━━━━━━\n"
            + custom_emoji("digit_1") + " <b>ትዕዛዞችና ክፍያ ማጠናቀቅ</b>\n"
            + "ክፍያ ከማጠናቀቅዎ በፊት ምርቶችን፣ ብዛቶችንና ጠቅላላ ዋጋውን ይመልከቱ። ክፍያ ማጠናቀቅ በተሳካ ሁኔታ ሲጠናቀቅ ትዕዛዝ ይፈጠራል። ሁኔታውን በMy Orders ይከታተሉ። ትዕዛዝ መሰረዝ የሚቻለው ሁኔታው Pending Payment ሲሆን ብቻ ነው። በሌሎች ሁኔታዎች ያሉ ትዕዛዞችን በቦቱ መሰረዝ አይቻልም። እገዛ ከፈለጉ Support ያነጋግሩ።\n\n"
            + custom_emoji("digit_2") + " <b>ጋሪና የምርት መኖር</b>\n"
            + "ምርትን ወደ ጋሪ ማስገባት ክምችቱን አያስይዝም ወይም ዋጋውን አያስቀምጥም። ከክፍያ በፊት የምርት መኖርና ዋጋ ሊቀየር ይችላል። ትዕዛዝ ሲያስገቡ ክምችቱ ይፈተሻል። ክፍያ በተሳካ ሁኔታ ሲጠናቀቅ ጋሪዎ ይጸዳል። ትዕዛዝ መሰረዝ ምርቶቹን በራስ-ሰር ወደ ጋሪዎ አይመልስም። ክፍያ ማጠናቀቅ ካልተሳካ ጋሪዎ እንደነበረ ይቆያል።\n\n"
            + custom_emoji("digit_3") + " <b>ክፍያዎችና ማረጋገጫ</b>\n"
            + "የትዕዛዝ ክፍያ ዘዴዎች Telebirr፣ CBE Birr፣ CBE Bank Transfer እና ለብቁ ትዕዛዞች Wallet ናቸው። የክፍያ መመሪያውን ይከተሉና የተጠቀሰውን ትክክለኛ መጠን ይክፈሉ። ክፍያ ከተረጋገጠ በኋላ ትዕዛዞችን እናስኬዳለን። የተለየ መጠን ወይም ሌሎች ልዩ ሁኔታዎች በእጅ ግምገማ ሊፈልጉ ይችላሉ። ክፍያ የሚጠብቅ ትዕዛዝ በተጠቀሰው የክፍያ ጊዜ ውስጥ ይክፈሉ።\n\n"
            + custom_emoji("digit_4") + " <b>የኪስ ቦርሳ</b>\n"
            + "የኪስ ቦርሳ ገንዘብ በTelebirr ወይም CBE Bank Transfer ብቻ ማስገባት ይቻላል። ለCBE Bank Transfer የCBE ኦፊሴላዊ የደረሰኝ ሊንክ ማቅረብ አለብዎት። ገንዘቡ የሚጨመረው በተሳካ ሁኔታ ከተረጋገጠ በኋላ ብቻ ነው። በቂ ቀሪ ሂሳብ ካለዎት ለብቁ ትዕዛዞች በWallet መክፈል ይችላሉ። ግብይቶች በየኪስ ቦርሳ ታሪክዎ ይታያሉ። ከWallet ገንዘብ ማውጣት አይደገፍም።\n\n"
            + custom_emoji("digit_5") + " <b>ገንዘብ ተመላሽ</b>\n"
            + "የተመላሽ ጥያቄዎች ከትዕዛዙና ከተረጋገጠው ክፍያ ጋር ተያይዘው ይመረመራሉ። የተፈቀደ ተመላሽ ወደ ደንበኛው የኪስ ቦርሳ ይጨመራል። የተሳሳተ መጠን ወይም ድግግሞሽ ያለው ክፍያ ለየብቻ ይመረመራል፤ ተመላሽ በራስ-ሰር አይፈጸምም። የትዕዛዝ ቁጥርዎንና ተዛማጅ የግብይት ቁጥርዎን ይዘው Support ያነጋግሩ።\n\n"
            + custom_emoji("digit_6") + " <b>ማድረስና መሰረዝ</b>\n"
            + "ምርት ወይም አገልግሎት የሚደርስበት ወይም የሚጠናቀቅበት ሁኔታ በታዘዙት ምርት ወይም አገልግሎትና በትዕዛዙ ሁኔታ ላይ ይመረኮዛል። ሂደቱን በMy Orders ይከታተሉ። ችግር ካለ የትዕዛዝ ቁጥርዎን ይዘው Support ያነጋግሩ። ትዕዛዝ መሰረዝ የሚቻለው ሁኔታው Pending Payment ሲሆን ብቻ ነው፤ በሌሎች ሁኔታዎች ያሉ ትዕዛዞችን በቦቱ መሰረዝ አይቻልም።\n\n"
            + custom_emoji("digit_7") + " <b>ዘመቻዎች</b>\n"
            + "የቅናሽ ዘመቻዎች ዝቅተኛ የግዢ መጠን፣ ዝቅተኛ የተከፈሉ ትዕዛዞች ብዛት፣ ከፍተኛ የቅናሽ ገደብ ወይም የተገደበ የይገባኛል ጥያቄ ብዛት ሊኖራቸው ይችላል። እያንዳንዱ ዘመቻ የራሱ የሚሰራበት ቀን፣ የብቁነት መስፈርት፣ ገደብና ሽልማት አለው። ከመሳተፍዎ በፊት የዘመቻውን ዝርዝር ያንብቡ። ዘመቻው ከመጀመሩ በፊት፣ ከተጠናቀቀ በኋላ፣ ንቁ ካልሆነ ወይም ገደቡ ከደረሰ ጥያቄ ማቅረብ ላይቻል ይችላል። ለሪፈራል ሽልማት ጓደኛዎ በዘመቻው ሊንክ መመዝገብና ብቁ ተብሎ የተዘረዘረ አገልግሎት ማጠናቀቅ አለበት። መመዝገብ ብቻውን በቂ አይደለም። የተለመዱ የአየር ሰዓት ወይም የዳታ ግዢዎች የሚቆጠሩት ያ አገልግሎት ብቁ ተብሎ ከተዘረዘረ ብቻ ነው።\n\n"
            + custom_emoji("digit_8") + " <b>ሽልማቶች</b>\n"
            + "የሽልማት ዓይነትና የመጠየቂያ ደረጃዎች በዘመቻው ላይ ይመረኮዛሉ። አንዳንድ ቅናሾች የሽልማት ኮድ ይጠቀማሉ፤ ሌሎች ሽልማቶች የኪስ ቦርሳ ገንዘብ፣ ብቁ ተጨማሪ አገልግሎት ወይም አካላዊ ስጦታ ሊሆኑ ይችላሉ። የሪፈራልና የደረጃ ሽልማቶች የዘመቻውን መስፈርቶች ማሟላት ይጠይቃሉ። በዕጣ መሳተፍ ሽልማት እንደሚያገኙ ዋስትና አይደለም። በቦቱ የሽልማት ሁኔታዎንና መመሪያዎችን ይመልከቱ። አካላዊ ስጦታዎች የተለየ የማድረሻ ዝግጅት ሊፈልጉ ይችላሉ።\n\n"
            + custom_emoji("digit_9") + " <b>ግላዊነትና ድጋፍ</b>\n"
            + "የTelegram መለያዎ የደንበኛ መለያዎን ለመለየት ይጠቅማል። የመለያ፣ የትዕዛዝና የግብይት ማጣቀሻዎች አገልግሎቱን ለማስኬድ፣ ክፍያዎችን ለማረጋገጥና ለድጋፍ ጥያቄዎች ምላሽ ለመስጠት ይጠቅማሉ። ለችግሩ የሚያስፈልገውን መረጃ ብቻ ያጋሩ። የይለፍ ቃል፣ PIN፣ የአንድ ጊዜ ማረጋገጫ ኮድ ወይም የሌላ ሰው የግል መረጃ ፈጽሞ አያጋሩ። ፖሊሲን ለመረዳት ወይም ችግርን ለመፍታት እገዛ ከፈለጉ Support ያነጋግሩ።"
        ),

    },
}

METHODS: dict[str, dict[str, dict[str, str]]] = {
    "en": {
        "telebirr": {"name": "Telebirr", "number": "Telebirr number", "app": "the Telebirr app", "target": "number", "providers": "Telebirr"},
        "cbe_birr": {"name": "CBE Birr", "number": "CBE Birr number", "app": "the CBE Birr app", "target": "number", "providers": "CBE Birr"},
        "bank_transfer": {"name": "CBE Bank", "number": "CBE account number", "app": "the CBE mobile banking app", "target": "account", "providers": "CBE"},
        "wallet": {"name": "Wallet", "number": "", "app": "", "target": "", "providers": ""},
    },
    "am": {
        "telebirr": {"name": "ቴሌብር", "number": "የቴሌብር ቁጥር", "app": "የቴሌብር መተግበሪያ", "target": "ቁጥር", "providers": "ቴሌብር"},
        "cbe_birr": {"name": "CBE ብር", "number": "የCBE ብር ቁጥር", "app": "የCBE ብር መተግበሪያ", "target": "ቁጥር", "providers": "CBE ብር"},
        "bank_transfer": {"name": "CBE ባንክ", "number": "የCBE አካውንት ቁጥር", "app": "የCBE ሞባይል ባንኪንግ መተግበሪያ", "target": "አካውንት", "providers": "CBE"},
        "wallet": {"name": "የኪስ ቦርሳ", "number": "", "app": "", "target": "", "providers": ""},
    },
}


# Convert customer-facing message icons contextually to Telegram custom emojis.
_MESSAGE_EMOJI_REPLACEMENTS = {
    'choose_language': {0x1F310: 'globe'},
    'welcome': {0x26A1: 'brand', 0x1F381: 'welcome_gift', 0x1F447: 'navigation', 0x1F45B: 'welcome_wallet', 0x1F4B3: 'payments'},
    'menu_title': {0x26A1: 'brand', 0x1F447: 'navigation'},
    'btn_shop': {0x1F6CD: 'store'},
    'btn_cart': {0x1F6D2: 'cart'},
    'btn_orders': {0x1F4E6: 'orders'},
    'btn_language': {0x1F310: 'language'},
    'btn_help': {0x2753: 'help'},
    'btn_back': {0x2B05: 'back'},
    'btn_menu': {0x1F3E0: 'home'},
    'btn_buy_now': {0x279C: 'buy_now_arrow'},
    'btn_add_to_cart': {0x1F6D2: 'cart'},
    'cart_item_added': {0x2705: 'success'},
    'cart_title': {0x1F6D2: 'cart'},
    'cart_empty': {0x1F6D2: 'cart'},
    'btn_checkout': {0x2705: 'confirm'},
    'btn_apply_reward': {0x1F39F: 'ticket'},
    'btn_change_reward': {0x1F504: 'processing'},
    'btn_remove_reward': {0x2716: 'close_x'},
    'cart_reward_prompt': {0x1F39F: 'ticket'},
    'cart_reward_invalid': {0x274C: 'warning'},
    'cart_reward_preview': {0x1F39F: 'ticket'},
    'btn_remove': {0x1F5D1: 'delete'},
    'btn_continue_shopping': {0x1F6CD: 'store'},
    'btn_view_cart': {0x1F6D2: 'cart'},
    'btn_order_now': {0x1F6D2: 'cart'},
    'btn_confirm': {0x2705: 'confirm'},
    'btn_cancel': {0x274C: 'cancel'},
    'btn_cancel_order': {0x274C: 'cancel'},
    'btn_pay': {0x1F4B3: 'payments'},
    'btn_change_method': {0x1F504: 'processing'},
    'shop_title': {0x1F447: 'navigation', 0x1F6CD: 'store'},
    'category_title': {0x1F447: 'navigation'},
    'product_card': {0x1F4B0: 'money', 0x1F4E6: 'products'},
    'ask_field': {0x270D: 'write'},
    'ask_field_optional': {0x270D: 'write'},
    'confirm_order': {0x1F4B0: 'money', 0x1F4E6: 'products', 0x1F9FE: 'receipt'},
    'order_created': {0x2714: 'success', 0x1F447: 'navigation'},
    'no_methods': {0x1F615: 'error_sad'},
    'choose_method': {0x1F4B3: 'payments'},
    'send_text': {0x1F4DD: 'note'},
    'pay_title': {0x1F4B3: 'payments'},
    'pay_order': {0x1F9FE: 'receipt'},
    'pay_item': {0x1F4E6: 'products'},
    'pay_amount': {0x1F4B0: 'money'},
    'pay_send': {0x1F4E4: 'share'},
    'pay_name': {0x1F464: 'contact'},
    'pay_steps': {0x1F4CB: 'clipboard'},
    'pay_important': {0x26A0: 'warning_triangle'},
    'pay_tip': {0x26A1: 'information'},
    'proof_verified': {0x2714: 'success'},
    'proof_pending': {0x23F0: 'clock'},
    'proof_review': {0x23F0: 'clock'},
    'proof_not_found': {0x1F914: 'thinking'},
    'bank_ask_account': {0x1F3E6: 'bank'},
    'bank_ask_name': {0x1F464: 'contact'},
    'claim_conflict': {0x26A0: 'warning_triangle'},
    'order_cancel_conflict': {0x26A0: 'warning_triangle'},
    'orders_title': {0x1F447: 'down', 0x1F4E6: 'orders'},
    'order_detail': {0x1F516: 'receipt', 0x1F4B0: 'money', 0x1F4E6: 'products', 0x1F4CD: 'target', 0x1F9FE: 'receipt'},
    'order_cancelled': {0x274C: 'status_cancelled'},
    'error_generic': {0x1F615: 'error_sad'},
    'wallet_insufficient_balance': {0x1F4B0: 'money'},
    'error_unreachable': {0x1F50C: 'connection_error'},
    'help': {0x2753: 'help', 0x2B50: 'stars', 0x1F45B: 'welcome_wallet', 0x1F464: 'profile', 0x1F4B3: 'payments', 0x1F6CD: 'store', 0x1F90D: 'support', 0x1F4D8: 'document', 0x23F3: 'loading', 0x1F4DC: 'document', 0x1F512: 'security'},
    'n_paid': {0x2705: 'status_paid'},
    'n_review': {0x23F0: 'pending'},
    'n_rejected': {0x274C: 'warning'},
    'n_processing': {0x1F504: 'processing'},
    'n_completed': {0x1F389: 'campaign_complete'},
    'n_cancelled': {0x274C: 'status_cancelled'},
    'n_expired': {0x274C: 'status_expired'},
    'n_refunded': {0x21A9: 'money'},
    'status_paid': {0x2705: 'status_paid'},
    'status_processing': {0x1F6E0: 'processing'},
    'status_completed': {0x1F389: 'campaign_complete'},
    'status_cancelled': {0x274C: 'status_cancelled'},
    'status_expired': {0x274C: 'status_expired'},
    'lang_set': {0x2705: 'success'},
    'pick_option': {0x1F447: 'navigation'},
    'btn_pending': {0x1F7E1: 'pending_yellow'},
    'btn_profile': {0x1F464: 'profile'},
    'btn_wallet': {0x1F45B: 'welcome_wallet'},
    'wallet_coming_soon': {0x1F45B: 'welcome_wallet'},
    'wallet_title': {0x1F45B: 'welcome_wallet'},
    'wallet_btn_deposit': {0x2795: 'add'},
    'wallet_btn_deposit_history': {0x1F9FE: 'receipt'},
    'wallet_btn_transactions': {0x1F4CA: 'analytics'},
    'wallet_btn_refresh': {0x1F504: 'loading'},
    'wallet_deposit_title': {0x2795: 'add'},
    'wallet_deposit_invalid_cbe_receipt_link': {0x26A0: 'warning_triangle'},
    'wallet_deposit_submitted': {0x2705: 'success'},
    'wallet_deposit_invalid_amount': {0x26A0: 'warning_triangle'},
    'wallet_deposit_invalid_reference': {0x26A0: 'warning_triangle'},
    'wallet_deposits_title': {0x1F9FE: 'receipt'},
    'wallet_transactions_title': {0x1F4CA: 'analytics'},
    'wallet_deposit_item': {0x1F4B3: 'payments'},
    'personal_gift_assigned_notification': {0x1F381: 'welcome_gift'},
    'reward_delivery_completed_notification': {0x2705: 'success'},
    'milestone_reward_wallet_notification': {0x1F389: 'campaign_complete'},
    'milestone_reward_delivery_notification': {0x1F389: 'campaign_complete'},
    'referral_reward_wallet_notification': {0x1F389: 'campaign_complete'},
    'referral_reward_delivery_notification': {0x1F389: 'campaign_complete'},
    'wallet_deposit_verified_notification': {0x2705: 'success'},
    'wallet_deposit_rejected_notification': {0x274C: 'warning'},
    'wallet_transaction_debited_notification': {0x1F4B3: 'payments'},
    'wallet_transaction_refunded_notification': {0x21A9: 'money'},
    'wallet_deposit_admin_approved_notification': {0x2705: 'success'},
    'wallet_payment_success': {0x2705: 'success'},
    'wallet_payment_insufficient': {0x26A0: 'warning_triangle'},
    'btn_support': {0x1F4AC: 'support'},
    'btn_policies': {0x1F4DC: 'document'},
    'btn_channel': {0x1F4E3: 'channel'},
    'btn_campaigns': {0x1F3F7: 'campaign_tag'},
    'campaigns_title': {0x2B50: 'stars'},
    'campaign_announcement_title': {0x1F4E2: 'notification'},
    'campaign_item': {0x1F3AF: 'target'},
    'campaign_reward_percentage': {0x1F4B8: 'discount'},
    'campaign_reward_fixed': {0x1F4B8: 'discount'},
    'campaign_minimum_orders': {0x1F4E6: 'orders'},
    'campaign_minimum_purchase': {0x1F6D2: 'cart'},
    'campaign_remaining': {0x1F39F: 'ticket'},
    'campaign_claim_button': {0x1F381: 'welcome_gift'},
    'campaign_claim_success': {0x1F389: 'campaign_complete'},
    'campaign_claim_failed': {0x26A0: 'warning_triangle'},
    'btn_discount_campaigns': {0x1F3F7: 'campaign_tag'},
    'campaigns_menu_title': {0x1F3F7: 'campaign_tag'},
    'btn_referrals': {0x1F381: 'rewards'},
    'btn_milestones': {0x1F3C6: 'trophy'},
    'milestones_title': {0x1F3C6: 'trophy'},
    'milestone_item': {0x1F3AF: 'target'},
    'milestone_progress': {0x1F4E6: 'orders'},
    'milestone_reward': {0x1F381: 'welcome_gift'},
    'milestone_claim_status': {0x1F3C6: 'trophy'},
    'referrals_title': {0x1F381: 'rewards'},
    'referral_campaign': {0x1F3C6: 'trophy'},
    'referral_progress': {0x1F4CA: 'analytics'},
    'referral_pending': {0x23F3: 'pending_yellow'},
    'referral_qualified': {0x2705: 'success'},
    'referral_target': {0x1F3AF: 'target'},
    'referral_reward': {0x1F381: 'welcome_gift'},
    'referral_claim': {0x1F3C6: 'trophy'},
    'referral_invite': {0x1F517: 'link'},
    'referral_share': {0x1F4E4: 'share'},
    'btn_reviews': {0x2B50: 'stars'},
    'btn_logs': {0x1F9FE: 'logs'},
    'btn_my_rewards': {0x1F381: 'rewards'},
    'my_rewards_title': {0x1F381: 'rewards'},
    'btn_my_recipients': {0x1F381: 'rewards'},
    'recipients_title': {0x1F381: 'rewards'},
    'recipients_empty': {0x1F381: 'rewards'},
    'recipient_add': {0x2795: 'add'},
    'recipient_saved': {0x2705: 'success'},
    'recipient_detail': {0x1F381: 'rewards'},
    'recipient_edit': {0x270F: 'edit'},
    'recipient_delete': {0x1F5D1: 'delete'},
    'recipient_deleted': {0x2705: 'success'},
    'btn_change_language': {0x1F310: 'language'},
    'pending_title': {0x23F3: 'pending_yellow', 0x1F447: 'navigation'},
    'pending_empty': {0x1F389: 'campaign_complete'},
    'profile': {0x1F464: 'profile', 0x1FAAA: 'contact', 0x1F194: 'contact', 0x1F517: 'link', 0x1F4C5: 'calendar', 0x1F310: 'globe', 0x2705: 'success', 0x2714: 'success', 0x1F4E6: 'orders'},
    'support': {0x1F90D: 'support'},
    'policies': {0x1F4C4: 'document'},
}

_MESSAGE_EMOJI_SEQUENCES = {
    'policies': {
        ''.join(chr(code) for code in (0x31, 0xFE0F, 0x20E3)): 'digit_1',
        ''.join(chr(code) for code in (0x32, 0xFE0F, 0x20E3)): 'digit_2',
        ''.join(chr(code) for code in (0x33, 0xFE0F, 0x20E3)): 'digit_3',
        ''.join(chr(code) for code in (0x34, 0xFE0F, 0x20E3)): 'digit_4',
    },
}

for _messages in TEXTS.values():
    for _key, _icons in _MESSAGE_EMOJI_REPLACEMENTS.items():
        if _key not in _messages:
            continue
        for _codepoint, _icon_name in _icons.items():
            _parts = re.split(
                r"(<tg-emoji\b[^>]*>.*?</tg-emoji>)",
                _messages[_key],
                flags=re.DOTALL,
            )
            _messages[_key] = "".join(
                _part.replace(chr(_codepoint), custom_emoji(_icon_name))
                if _index % 2 == 0 else _part
                for _index, _part in enumerate(_parts)
            )
        for _sequence, _icon_name in _MESSAGE_EMOJI_SEQUENCES.get(_key, {}).items():
            _parts = re.split(
                r"(<tg-emoji\b[^>]*>.*?</tg-emoji>)",
                _messages[_key],
                flags=re.DOTALL,
            )
            _messages[_key] = "".join(
                _part.replace(_sequence, custom_emoji(_icon_name))
                if _index % 2 == 0 else _part
                for _index, _part in enumerate(_parts)
            )

# Remove leftover text variation selectors without altering custom-emoji fallbacks.
for _messages in TEXTS.values():
    for _key, _template in _messages.items():
        _parts = re.split(r"(<tg-emoji\b[^>]*>.*?</tg-emoji>)", _template, flags=re.DOTALL)
        _messages[_key] = "".join(
            _part if _index % 2 else _part.replace(chr(0xFE0F), "")
            for _index, _part in enumerate(_parts)
        )
# ---------------------------------------------------------------- menu labels (persistent bottom bar)
MENU_LABELS: dict[str, set[str]] = {
    action: {button_text(TEXTS[lang][f"btn_{action}"]) for lang in LANGS}
    for action in ("shop", "cart", "orders", "wallet", "profile", "language", "help", "logs", "channel", "campaigns", "pending", "support", "referrals")
}

# ---------------------------------------------------------------- icons picked from a name
def category_icon(name: str | None, default: str = "products") -> str:
    return custom_emoji(visual_key_for_name(name, default=default))



def esc(value) -> str:
    """HTML-escape anything that came from a user or from the admin's catalog."""
    return html.escape("" if value is None else str(value))


def t(lang: str, key: str, **kwargs) -> str:
    table = TEXTS.get(lang) or TEXTS["en"]
    template = table[key]
    return template.format(**kwargs) if kwargs else template


def product_money(value) -> str:
    """Format catalogue prices without insignificant decimal zeros."""
    try:
        rendered = format(Decimal(str(value)), "f")
        if "." in rendered:
            rendered = rendered.rstrip("0").rstrip(".")
        return rendered
    except (InvalidOperation, ValueError, TypeError):
        return str(value)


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


def order_status_label(lang: str, status: str) -> str:
    """Keep custom emoji outside bold markup in Telegram order details."""
    label = status_label(lang, status)
    match = re.match(
        r'(<tg-emoji\b[^>]*>.*?</tg-emoji>)\s*(.*)',
        label,
        flags=re.DOTALL,
    )
    if match:
        emoji, text = match.groups()
        return f"{emoji} <b>{text}</b>"
    return f"<b>{label}</b>"


def progress_line(lang: str, status: str) -> str:
    """A small three-step tracker: Payment, Processing, Delivered."""
    marks = {
        "pending_payment": ("pending_yellow", "progress_empty", "progress_empty"),
        "payment_submitted": ("pending_yellow", "progress_empty", "progress_empty"),
        "paid": ("success", "pending_yellow", "progress_empty"),
        "processing": ("success", "pending_yellow", "progress_empty"),
        "completed": ("success", "success", "success"),
    }.get(status)
    if marks is None:
        return ""
    return "\n".join([
        f"{custom_emoji(marks[0])} {t(lang, 'prog_payment')}",
        f"{custom_emoji(marks[1])} {t(lang, 'prog_processing')}",
        f"{custom_emoji(marks[2])} {t(lang, 'prog_done')}",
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
    payment_icon = {
        "telebirr": "telebirr",
        "cbe_birr": "cbe_birr",
        "bank_transfer": "bank_transfer",
    }.get(method, "payments")

    blocks = []
    for account in accounts:
        lines = [
            f"{custom_emoji(payment_icon)} {names['number']}",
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
        *([t(lang, "pay_bank_transfer_note")] if method == "bank_transfer" else []),
        "",
        t(lang, "pay_important"),
        t(lang, "pay_rule_exact"),
        t(lang, "pay_rule_once"),
        verification_rule,
        t(lang, "pay_rule_hold", minutes=hold_minutes),
        "",
        t(lang, "pay_tip"),
    ])
