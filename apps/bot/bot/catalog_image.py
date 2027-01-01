"""Render the live product catalogue as a Telegram-friendly image."""

from __future__ import annotations

from decimal import Decimal
from functools import lru_cache
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from bot.texts import product_money

WIDTH = 1080
PAD = 54

BACKGROUND = "#071426"
CARD = "#10243A"
CARD_ALT = "#132B43"
ACCENT = "#20D6C2"
GREEN = "#35D69A"
TEXT = "#F1F6FC"
MUTED = "#9CB2C8"
DIVIDER = "#29445E"

FONT_DIR = Path(__file__).resolve().parent.parent / "assets" / "fonts"
FONT_LATIN_REGULAR = FONT_DIR / "noto-sans" / "NotoSans-Regular.ttf"
FONT_LATIN_BOLD = FONT_DIR / "noto-sans" / "NotoSans-Bold.ttf"
FONT_ETHIOPIC_REGULAR = (
    FONT_DIR / "noto-sans-ethiopic" / "NotoSansEthiopic-Regular.ttf"
)
FONT_ETHIOPIC_BOLD = (
    FONT_DIR / "noto-sans-ethiopic" / "NotoSansEthiopic-Bold.ttf"
)


def _is_ethiopic(char: str) -> bool:
    code = ord(char)
    return (
        0x1200 <= code <= 0x137F
        or 0x1380 <= code <= 0x139F
        or 0x2D80 <= code <= 0x2DDF
        or 0xAB00 <= code <= 0xAB2F
    )


def _text_runs(text: str) -> list[tuple[bool, str]]:
    """Split text into Ethiopic and non-Ethiopic runs."""
    runs: list[tuple[bool, str]] = []
    current_script: bool | None = None
    current_text: list[str] = []

    for char in str(text):
        script = _is_ethiopic(char)

        if current_text and script != current_script:
            runs.append((bool(current_script), "".join(current_text)))
            current_text = []

        current_script = script
        current_text.append(char)

    if current_text:
        runs.append((bool(current_script), "".join(current_text)))

    return runs


@lru_cache(maxsize=128)
def _font(size: int, bold: bool = False, ethiopic: bool = False):
    if ethiopic:
        path = FONT_ETHIOPIC_BOLD if bold else FONT_ETHIOPIC_REGULAR
    else:
        path = FONT_LATIN_BOLD if bold else FONT_LATIN_REGULAR

    return ImageFont.truetype(
        path,
        size,
        layout_engine=ImageFont.Layout.RAQM,
    )


def _text_width(draw, text: str, size: int, bold: bool = False) -> float:
    width = 0.0

    for ethiopic, run in _text_runs(text):
        font = _font(size, bold=bold, ethiopic=ethiopic)
        width += draw.textlength(run, font=font)

    return width


def _draw_text(
    draw,
    xy: tuple[int, int],
    text: str,
    size: int,
    fill: str,
    bold: bool = False,
) -> None:
    x, y = xy

    for ethiopic, run in _text_runs(text):
        font = _font(size, bold=bold, ethiopic=ethiopic)
        draw.text((round(x), y), run, font=font, fill=fill)
        x += draw.textlength(run, font=font)


def _wrap(
    draw,
    text: str,
    size: int,
    max_width: int,
    bold: bool = False,
) -> list[str]:
    """Wrap mixed-language text without splitting ordinary words."""
    words = str(text).split()

    if not words:
        return [""]

    lines: list[str] = []
    current = ""

    for word in words:
        candidate = f"{current} {word}".strip()

        if current and _text_width(draw, candidate, size, bold) > max_width:
            lines.append(current)
            current = word
        else:
            current = candidate

    if current:
        lines.append(current)

    return lines



def _paginate_catalog_groups(
    groups: list[tuple[str, list[dict]]],
    max_products: int = 15,
) -> list[list[tuple[str, list[dict]]]]:
    """Split catalogue groups into pages without separating category labels from products."""
    if max_products < 1:
        raise ValueError("max_products must be at least 1")

    pages: list[list[tuple[str, list[dict]]]] = []
    page: list[tuple[str, list[dict]]] = []
    page_count = 0

    for category, products in groups:
        for product in products:
            if page_count == max_products:
                pages.append(page)
                page = []
                page_count = 0

            if page and page[-1][0] == category:
                page[-1][1].append(product)
            else:
                page.append((category, [product]))

            page_count += 1

    if page:
        pages.append(page)

    return pages


def render_catalog_images(
    groups: list[tuple[str, list[dict]]],
    lang: str = "en",
) -> list[bytes]:
    """Return one PNG image per catalogue page."""
    total_count = sum(len(products) for _, products in groups)
    return [
        render_catalog_image(page, lang, total_count=total_count)
        for page in _paginate_catalog_groups(groups)
    ]

def render_catalog_image(
    groups: list[tuple[str, list[dict]]],
    lang: str = "en",
    total_count: int | None = None,
) -> bytes:
    """Return a PNG image containing a bordered, three-column product catalogue."""
    products = [
        product
        for _, category_products in groups
        for product in category_products
    ]
    count = len(products) if total_count is None else total_count

    title = (
        f"Available Products ({count})"
        if lang == "en"
        else f"\u12a0\u1201\u1295 \u1260\u12ad\u121d\u127d\u1275 \u12eb\u1209 \u121d\u122d\u1276\u127d ({count})"
    )
    headings = (
        ("PRODUCT", "PRICE (ETB)" if all((p.get("currency") or "ETB") == "ETB" for p in products) else "PRICE / UNIT", "STOCK")
        if lang == "en"
        else ("\u121d\u122d\u1275", "\u12e8\u12a0\u1291\u12f5 \u12cb\u130b", "\u1265\u12db\u1275")
    )

    title_size = 39
    subtitle_size = 21
    category_size = 25
    header_size = 20
    product_size = 22
    value_size = 21
    small_size = 18

    measurement = Image.new("RGB", (WIDTH, 100), BACKGROUND)
    measure = ImageDraw.Draw(measurement)

    # Fixed column boundaries keep every row aligned.
    left = PAD
    right = WIDTH - PAD
    product_right = 650
    price_right = 850
    column_edges = (left, product_right, price_right, right)
    product_text_width = product_right - left - 92

    row_specs: list[tuple[str, dict | None, list[str], int]] = []
    for category, category_products in groups:
        row_specs.append((category, None, [], 62))
        for product in category_products:
            name_lines = _wrap(
                measure,
                product.get("name") or "Unnamed product",
                product_size,
                product_text_width,
            )
            if len(name_lines) > 10:
                name_lines = name_lines[:10]
                last_line = name_lines[-1]
                while last_line and (
                    _text_width(
                        measure, f"{last_line}?", product_size
                    ) > product_text_width
                ):
                    last_line = last_line[:-1].rstrip()
                name_lines[-1] = f"{last_line}?"
            row_height = max(68, 24 + len(name_lines) * 31)
            row_specs.append(("", product, name_lines, row_height))

    height = 230 + 64 + sum(spec[3] for spec in row_specs) + 76
    image = Image.new("RGB", (WIDTH, height), BACKGROUND)
    draw = ImageDraw.Draw(image)

    # Decorative title panel.
    draw.rounded_rectangle(
        (PAD, 36, WIDTH - PAD, 190),
        radius=28,
        fill=CARD,
        outline="#1C5260",
        width=2,
    )
    draw.rounded_rectangle(
        (PAD, 36, PAD + 10, 190),
        radius=5,
        fill=ACCENT,
    )
    _draw_text(draw, (PAD + 34, 61), title, title_size, TEXT, bold=True)

    subtitle = (
        "Live stock  |  Unit prices  |  Updated from the store"
        if lang == "en"
        else "BRO CODE 5G  |  LIVE CATALOGUE"
    )
    _draw_text(draw, (PAD + 36, 125), subtitle, subtitle_size, MUTED)

    y = 216
    header_bottom = y + 64
    draw.rectangle((left, y, right, header_bottom), fill="#17415A")
    for edge in column_edges:
        draw.line((edge, y, edge, header_bottom), fill=ACCENT, width=2)
    draw.line((left, y, right, y), fill=ACCENT, width=2)
    draw.line((left, header_bottom, right, header_bottom), fill=ACCENT, width=2)

    header_positions = (
        (left + 20, headings[0]),
        (product_right + 12, headings[1]),
        (price_right + 12, headings[2]),
    )
    for x, heading in header_positions:
        _draw_text(draw, (x, y + 19), heading, header_size, ACCENT, bold=True)

    y = header_bottom
    product_index = 0

    for category, product, name_lines, row_height in row_specs:
        bottom = y + row_height

        if product is None:
            draw.rectangle((left, y, right, bottom), fill="#15364C")
            draw.rectangle((left, y, left + 7, bottom), fill=GREEN)
            _draw_text(
                draw,
                (left + 24, y + 16),
                category,
                category_size,
                TEXT,
                bold=True,
            )
            draw.rectangle((left, y, right, bottom), outline=DIVIDER, width=2)
            y = bottom
            continue

        fill = CARD if product_index % 2 == 0 else CARD_ALT
        draw.rectangle((left, y, right, bottom), fill=fill)

        # Product marker and wrapped name.
        draw.ellipse(
            (left + 18, y + 23, left + 38, y + 43),
            fill=ACCENT,
        )
        text_height = len(name_lines) * 31
        text_y = y + max(12, (row_height - text_height) // 2)
        for line in name_lines:
            _draw_text(draw, (left + 52, text_y), line, product_size, TEXT)
            text_y += 31

        if product.get("pricing_mode") == "usdt":
            rate = Decimal(str(product.get("usdt_rate") or 0))
            rate_text = format(rate, "f")
            if "." in rate_text:
                rate_text = rate_text.rstrip("0").rstrip(".")
            price = f"{rate_text} ETB/USDT"
            quantity = Decimal(str(product.get("available_quantity") or 0))
            stock_text = format(quantity, "f")
            if "." in stock_text:
                stock_text = stock_text.rstrip("0").rstrip(".")
        else:
            price = f'{product_money(product.get("price", "0"))} {product.get("currency") or "ETB"}'
            quantity = Decimal(str(product.get("available_quantity") or 0))
            if quantity != quantity.to_integral_value():
                raise ValueError(
                    f"Non-USDT product {product.get('id')} has fractional stock: {quantity}"
                )
            stock_text = str(int(quantity))
        stock_color = GREEN if quantity > 3 else "#F5C76B"

        price_width = _text_width(draw, price, value_size, bold=True)
        price_x = product_right + max(
            12, (price_right - product_right - price_width) // 2
        )
        _draw_text(draw, (price_x, y + (row_height - value_size) // 2 - 2),
                   price, value_size, TEXT, bold=True)

        stock_width = _text_width(draw, stock_text, value_size, bold=True)
        stock_x = price_right + max(
            12, (right - price_right - stock_width) // 2
        )
        _draw_text(draw, (stock_x, y + (row_height - value_size) // 2 - 2),
                   stock_text, value_size, stock_color, bold=True)

        # Draw the complete rectangular cell grid.
        draw.rectangle((left, y, right, bottom), outline=DIVIDER, width=2)
        for edge in column_edges[1:-1]:
            draw.line((edge, y, edge, bottom), fill=DIVIDER, width=2)

        y = bottom
        product_index += 1

    footer_y = y + 24
    draw.line((PAD, footer_y, WIDTH - PAD, footer_y), fill=DIVIDER, width=2)

    footer = (
        "BRO CODE 5G  |  Thank you for shopping with us"
        if lang == "en"
        else "BRO CODE 5G"
    )
    _draw_text(draw, (PAD + 4, footer_y + 18), footer, small_size, MUTED)

    output = BytesIO()
    image.save(output, format="PNG", optimize=True)
    return output.getvalue()
