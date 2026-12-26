"""Centralized visual identity and Telegram Premium custom emoji support."""

from __future__ import annotations

import re
from html import escape

# Keep every custom emoji ID in this registry.
# The fallback is used in Telegram HTML and on clients without custom emoji.
EMOJI = {
    "brand": ("6271459718896554468", "⚡️"),
    "welcome_wave": ("5834660359482380973", "\U0001F44B"),
    "campaign_complete": ("4969862428075491925", "🏁"),
    "store": ("5377660214096974712", "🛍"),
    "products": ("5377660214096974712", "🛍"),
    "available_products": ("5915576233373995623", "\U0001F7E2"),
    "categories": ("5332586662629227075", "🗂"),
    "orders": ("5395463407589672312", "🟧"),
    "profile": ("5346136537123801643", "👤"),
    "help": ("5206479194388713063", "❓"),
    "document": ("5431420628978641216", "📄"),
    "payments": ("5213403875670765022", "💳"),
    "telebirr": ("5960632377339285724", "🏦"),
    "cbe_birr": ("5961050926197248588", "🏦"),
    "bank_transfer": ("5961054379350955385", "🏦"),
    "usdt": ("5242551409232069476", "💵"),
    "polygon_address": ("5841468522596667912", "🔗"),
    "bep20_address": ("5841357806929712097", "🔗"),
    "abyssinia_bank": ("5961015849199342153", "🏦"),
    "success": ("5206607081334906820", "✔️"),
    "pending": ("5348236797606379943", "⏰"),
    "processing": ("5345783284653636765", "🔄"),
    "support": ("5271909074068324419", "🤍"),
    "logs": ("5877618313139327986", "\U0001F9FE"),
    "language": ("5226734466315067436", "🔤"),
    "rewards": ("5193085063998224234", "🎁"),
    "navigation": ("5039937555403899813", "▶️"),
    "featured": ("5350501108659790021", "⭐️"),
    "warning": ("5188463524568926712", "⚠️"),
    "celebration": ("5193209274452425995", "🎉"),
    "status_expired": ("5273914604752216432", "❌"),
    "status_cancelled": ("4978734490479231794", "❌"),
    "status_paid": ("5812274453064717650", "✅"),
    "welcome_wallet": ("5215420556089776398", "👛"),
    "welcome_gift": ("5285376730003954510", "🎁"),
    "welcome_prompt": ("5348122332432965936", "👇"),
    "buy_myself": ("5269501182258205420", "🛍"),
    "gift_product": ("5226731292334235524", "🎁"),

    # Additional custom emojis supplied for the bot UI.
    "back": ("5352759161945867747", "🔙"),
    "cancel": ("5161208387957950108", "❌"),
    "confirm": ("6142988416620433201", "✅"),
    "security": ("5897604269141398480", "🔐"),
    "edit": ("5370951118698339120", "✏️"),
    "delete": ("5039614900280754969", "🗑"),
    "phone": ("5332531536723984111", "📞"),
    "bank": ("6143108886158123106", "🏦"),
    "receipt": ("5444856076954520455", "🧾"),
    "money": ("5039789890133296083", "💰"),
    "discount": ("5472030678633684592", "💸"),
    "calendar": ("5039534051816375152", "🗓"),
    "clock": ("5933544413740403607", "🕦"),
    "information": ("5334544901428229844", "ℹ️"),
    "analytics": ("5435958519624916850", "📊"),
    "notification": ("5926790564782546844", "🔔"),
    "loading": ("5213452215527677338", "⏳"),
    "cart": ("5271783639548441015", "🛒"),
    "out_of_stock": ("5854776233950187351", "🛒"),
    "airplane": ("5447630114726624483", "✈️"),
    "stars": ("5042061201983407048", "⭐"),
    "ghost": ("5206523956537865948", "👻"),
    "music": ("5217933090483098080", "🎵"),
    "film": ("5375464961822695044", "🎬"),
    "target": ("5310278924616356636", "🎯"),
    "campaign_tag": ("5298877105000439431", "🏷️"),
    "down": ("5470177992950946662", "👇"),
    "share": ("5433614747381538714", "📤"),
    "page": ("5271628569754222702", "📃"),
    "channel_menu": ("5458603970916270333", "\U0001F508"),
    "channel_one": ("5413422358071372326", "\U0001F4FA"),
    "channel_two": ("5440457429147997980", "\U0001FAF4"),
    "channel": ("6169983630400557876", "📣"),
    "add": ("5397906878908868839", "➕"),
    "arrow_right": ("5435955998479102657", "➡️"),
    "buy_now": ("4904613130295838898", "🛒"),
    "buy_now_arrow": ("5346105514575025401", "➜"),
    "home": ("5416041192905265756", "🏠"),
    "quantity": ("5226929552319594190", "🔢"),
    "error_sad": ("5276034759523318969", "☹️"),
    "thinking": ("5350705145376156068", "🤔"),
    "data": ("5469680227716189235", "📶"),
    "voice": ("5237988788164107500", "\U0001F4DE"),
    "limited": ("5924867329967002214", "\U0001F4F6"),
    "5g": ("5470064017403825560", "\U0001F4F6"),
    "sim": ("5832611406679118749", "\U0001F4F2"),
    "netflix": ("5418026554422750284", "\U0001F3AC"),
    "calendar_month": ("5431897022456145283", "📆"),
    "write": ("5458382591121964689", "✍️"),
    "note": ("5334882760735598374", "📝"),
    "unlimited": ("5364087614930431949", "♾️"),
    "connection_error": ("5463345378587849154", "🔌"),
    "globe": ("5447410659077661506", "🌐"),
    "clipboard": ("5345835159268641541", "📋"),
    "link": ("5271974997521350631", "🔗"),
    "settings": ("5366231924597604153", "⚙️"),
    "trophy": ("5188344996356448758", "🏆"),
    "close_x": ("5418176590515285448", "✖️"),
    "star_struck": ("5305434291700784771", "🤩"),
    "warning_triangle": ("5965436800771034265", "🔺"),
    "new": ("5041852827350074289", "🆕"),
    "ticket": ("5431653802753159903", "🎟️"),
    "contact": ("5332724926216428039", "📇"),
    "admin": ("6269458311381258421", "👩‍💻"),
    "unlocked": ("5291873529464122510", "🔓"),
    "red_circle": ("5192945636474894342", "🔴"),

    # Product and service brand icons.
    "chatgpt": ("5472246178617765188", "🎨"),
    "snapchat": ("5330248916224983855", "📱"),
    "telegram_premium": ("5897501460509234625", "⭐️"),
    "tiktok_coin": ("5199552030615558774", "🪙"),
    "tiktok": ("5474131686440584294", "📱"),
    "spotify": ("6010445807470253011", "🎧"),
    "gemini": ("5951817721468424817", "🤖"),
    "safaricom": ("5028746137645876535", "📈"),
    "digit_2": ("6084390266540658761", "2️⃣"),
    "digit_1": ("6084599663376208080", "1️⃣"),
    "digit_3": ("6084371493238608435", "3️⃣"),
    "digit_4": ("6082151433233239950", "4️⃣"),
    "digit_5": ("6084729272604298862", "5️⃣"),
    "digit_6": ("6082534041804870526", "6️⃣"),
    "digit_7": ("6082225530009031663", "7️⃣"),
    "digit_8": ("6082234777073619166", "8️⃣"),
    "digit_9": ("6082152790442906329", "9️⃣"),
    "digit_0": ("6084405320401031130", "0️⃣"),
    "letter_u": ("6082462655153443257", "U"),
    "letter_s": ("6082427410651812476", "S"),
    "letter_d": ("6082306047760929499", "D"),
    "letter_t": ("6082579130371543552", "T"),
    "flag_uk": ("5416093754715034051", "🇬🇧"),
    "flag_ethiopia": ("5269679685393989166", "🇪🇹"),
    "pending_yellow": ("5208447513475954676", "🟡"),
    "progress_empty": ("5271663509313173948", "▫️"),
}

# Alternative IDs retained for future selection or replacement.
EMOJI_ALTERNATIVES = {
    "cart": ("5071058265660457858", "🛒"),
    "cbe_birr": ("5960632377339285724", "🏦"),
    "rewards": ("6055362051465811500", "🎁"),
    "brand": ("5456140674028019486", "⚡"),
    "support": ("5958488797816559528", "❤️"),
    "campaign_tag": ("5240228673738527951", "🏷"),
}


def emoji_id(name: str) -> str:
    """Return the Telegram custom emoji ID for a registered name."""
    return EMOJI[name][0]


def emoji_fallback(name: str) -> str:
    """Return the ordinary Unicode equivalent of a registered emoji."""
    return EMOJI[name][1]


def custom_emoji(name: str) -> str:
    """Render a Telegram custom emoji in HTML, with a Unicode fallback."""
    custom_id, fallback = EMOJI[name]
    return f'<tg-emoji emoji-id="{custom_id}">{escape(fallback)}</tg-emoji>'


def format_product_name(name: str | None) -> str:
    """Escape product names and render USDT with its custom letter emojis."""
    parts = re.split(r"(USDT)", name or "", flags=re.IGNORECASE)

    return "".join(
        "".join(custom_emoji(f"letter_{letter.lower()}") for letter in part)
        if part.upper() == "USDT"
        else escape(part)
        for part in parts
    )


def button_text(text: str) -> str:
    """Remove Telegram custom-emoji markup and leading Unicode icons."""
    text = re.sub(r"<tg-emoji\b[^>]*>.*?</tg-emoji>\s*", "", text)
    return re.sub(r"^[^\w\s]+\s*", "", text, count=1)


def button_icon(name: str) -> str:
    """Return a registered custom emoji ID for a keyboard button."""
    return emoji_id(name)


# Resolve catalog icons from names. Brand-specific icons are deliberately
# not guessed: unknown products use the generic product icon.
_NAME_ICON_RULES = (
    (("usdt",), "usdt"),
    (("unlimited",), "unlimited"),
    (("limited",), "limited"),
    (("5g", "5 g"), "5g"),
    (("sim card", "sim activation", "sim"), "sim"),
    (("voice",), "voice"),
    (("netflix",), "netflix"),
    (("mega data", "megadata", "data"), "data"),
    (("tiktok coin", "tiktok coins"), "tiktok_coin"),
    (("telegram premium", "premium telegram"), "telegram_premium"),
    (("chatgpt", "chat gpt"), "chatgpt"),
    (("snapchat", "snap chat"), "snapchat"),
    (("tiktok",), "tiktok"),
    (("spotify",), "spotify"),
    (("gemini",), "gemini"),
    (("safaricom",), "data"),
    (("stars",), "featured"),
    (("telebirr",), "telebirr"),
    (("cbe birr", "cbe bank", "bank transfer", "bank"), "bank"),
    (("airtime", "recharge", "mobile top up", "phone", "telecom"), "phone"),
    (("gift", "reward", "voucher"), "rewards"),
    (("payment", "billing"), "payments"),
    (("category", "categories"), "categories"),
)


def visual_key_for_name(name: str | None, default: str = "products") -> str:
    """Return a registered custom-emoji key for a category or product name."""
    fallback = default if default in EMOJI else "products"
    lowered = (name or "").strip().lower()

    for keywords, icon_key in _NAME_ICON_RULES:
        if any(
            bool(re.search(rf"\b{re.escape(keyword)}\b", lowered))
            if keyword in {"sim", "usdt", "5g", "5 g"}
            else keyword in lowered
            for keyword in keywords
        ):
            return icon_key

    return fallback
