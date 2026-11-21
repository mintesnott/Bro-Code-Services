"""Render the live product catalogue as a Telegram-friendly image."""

from __future__ import annotations

from functools import lru_cache
from io import BytesIO
from PIL import Image, ImageDraw, ImageFont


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

FONT_LATIN_REGULAR = "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf"
FONT_LATIN_BOLD = "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"
FONT_ETHIOPIC_REGULAR = "/usr/share/fonts/truetype/noto/NotoSansEthiopic-Regular.ttf"
FONT_ETHIOPIC_BOLD = "/usr/share/fonts/truetype/noto/NotoSansEthiopic-Bold.ttf"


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


def render_catalog_image(groups: list[tuple[str, list[dict]]], lang: str = "en") -> bytes:
    """Return a PNG image containing all in-stock products and their prices."""
    products = [
        product
        for _, category_products in groups
        for product in category_products
    ]
    count = len(products)

    title = (
        f"Currently Available Products ({count})"
        if lang == "en"
        else f"አሁን በክምችት ያሉ ምርቶች ({count})"
    )
    headings = (
        ("PRODUCT", "PRICE / UNIT", "STOCK")
        if lang == "en"
        else ("ምርት", "የአንዱ ዋጋ", "ብዛት")
    )

    title_size = 39
    subtitle_size = 21
    category_size = 27
    header_size = 21
    product_size = 23
    value_size = 22
    small_size = 18

    measurement = Image.new("RGB", (WIDTH, 100), BACKGROUND)
    measure = ImageDraw.Draw(measurement)

    product_width = 510
    row_specs: list[tuple[str, dict | None, list[str], int]] = []

    for category, category_products in groups:
        row_specs.append((category, None, [], 76))

        for product in category_products:
            name_lines = _wrap(
                measure,
                product.get("name") or "Unnamed product",
                product_size,
                product_width,
            )
            row_height = max(76, 28 + len(name_lines) * 34)
            row_specs.append(("", product, name_lines, row_height))

    height = 230 + sum(spec[3] for spec in row_specs) + 80
    image = Image.new("RGB", (WIDTH, height), BACKGROUND)
    draw = ImageDraw.Draw(image)

    # Decorative header.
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
        "Live stock • Unit prices • Updated from the store"
        if lang == "en"
        else "የአሁኑ ክምችት • የአንዱ ዋጋ • ከሱቁ የተወሰደ"
    )
    _draw_text(draw, (PAD + 36, 125), subtitle, subtitle_size, MUTED)

    # Three-column table header.
    y = 216
    draw.rounded_rectangle(
        (PAD, y, WIDTH - PAD, y + 64),
        radius=16,
        fill="#17415A",
    )

    x_product = PAD + 24
    x_price = 650
    x_stock = 910

    _draw_text(draw, (x_product, y + 18), headings[0], header_size, ACCENT, bold=True)
    _draw_text(draw, (x_price, y + 18), headings[1], header_size, ACCENT, bold=True)
    _draw_text(draw, (x_stock, y + 18), headings[2], header_size, ACCENT, bold=True)

    y += 78
    product_index = 0

    for category, product, name_lines, row_height in row_specs:
        if product is None:
            draw.rounded_rectangle(
                (PAD, y, WIDTH - PAD, y + row_height - 10),
                radius=14,
                fill="#15364C",
            )
            draw.rounded_rectangle(
                (PAD, y, PAD + 7, y + row_height - 10),
                radius=4,
                fill=GREEN,
            )
            _draw_text(
                draw,
                (PAD + 26, y + 18),
                category,
                category_size,
                TEXT,
                bold=True,
            )
            y += row_height
            continue

        fill = CARD if product_index % 2 == 0 else CARD_ALT
        draw.rounded_rectangle(
            (PAD, y, WIDTH - PAD, y + row_height - 8),
            radius=13,
            fill=fill,
        )

        draw.ellipse(
            (PAD + 20, y + 24, PAD + 42, y + 46),
            fill=ACCENT,
        )

        text_y = y + max(15, (row_height - len(name_lines) * 34) // 2)

        for line in name_lines:
            _draw_text(draw, (PAD + 56, text_y), line, product_size, TEXT)
            text_y += 34

        price = f'{product.get("price", "0.00")} {product.get("currency") or "ETB"}'
        _draw_text(draw, (x_price, y + 24), price, value_size, TEXT, bold=True)

        quantity = int(product.get("available_quantity") or 0)
        stock_color = GREEN if quantity > 3 else "#F5C76B"

        draw.rounded_rectangle(
            (x_stock - 8, y + 15, WIDTH - PAD - 18, y + 58),
            radius=12,
            fill="#183D43",
        )
        _draw_text(
            draw,
            (x_stock + 8, y + 22),
            str(quantity),
            value_size,
            stock_color,
            bold=True,
        )

        y += row_height
        product_index += 1

    # Footer.
    draw.line(
        (PAD, y + 8, WIDTH - PAD, y + 8),
        fill=DIVIDER,
        width=2,
    )

    footer = (
        "BRO CODE 5G  •  Thank you for shopping with us"
        if lang == "en"
        else "BRO CODE 5G  •  ስለገዙን እናመሰግናለን"
    )
    _draw_text(draw, (PAD + 4, y + 28), footer, small_size, MUTED)

    output = BytesIO()
    image.save(output, format="PNG", optimize=True)
    return output.getvalue()
