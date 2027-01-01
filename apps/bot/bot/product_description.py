"""Render ordinary product descriptions with approved Telegram custom emojis."""
from __future__ import annotations

import re
from html import escape
from html.parser import HTMLParser

PRODUCT_DESCRIPTION_EMOJIS = {
    '5039827436737397847': '✨',
    '5188481279963715781': '🚀',
    '5431736674147114227': '🗂',
    '5373001317042101552': '📈',
    '5382013970905309819': '🎙',
    '5240241223632954241': '🚫',
    '5431456208487716895': '🎨',
    '5373012449597335010': '👤',
    '5456140674028019486': '⚡️',
    '5413879192267805083': '🗓',
    '5397782960512444700': '📌',
    '5039789890133296083': '💰',
    '5420323339723881652': '⚠️',
    '5251203410396458957': '🛡',
    '5296369303661067030': '🔒',
    '5413704112220949842': '⏰',
    '5389060590603874608': '🙅\u200d♂️',
    '5204045283666703353': '📦',
    '5271628569754222702': '📄',
    '5474535447726143004': '💵',
}

# Use the first supplied ID consistently when multiple IDs share a glyph.
_EMOJI_TO_ID: dict[str, str] = {}
for emoji_id, emoji in PRODUCT_DESCRIPTION_EMOJIS.items():
    _EMOJI_TO_ID.setdefault(emoji, emoji_id)

# Also accept common forms without the emoji presentation selector.
for emoji, emoji_id in tuple(_EMOJI_TO_ID.items()):
    if "\ufe0f" in emoji:
        _EMOJI_TO_ID.setdefault(emoji.replace("\ufe0f", ""), emoji_id)

_EMOJI_PATTERN = re.compile(
    "|".join(
        re.escape(item)
        for item in sorted(_EMOJI_TO_ID, key=len, reverse=True)
    )
)


def _render_text(data: str) -> str:
    """Escape text and convert recognized ordinary emojis to Telegram tags."""
    parts: list[str] = []
    position = 0

    for match in _EMOJI_PATTERN.finditer(data):
        parts.append(escape(data[position:match.start()]))

        emoji = match.group(0)
        emoji_id = _EMOJI_TO_ID[emoji]
        parts.append(
            f'<tg-emoji emoji-id="{emoji_id}">{escape(emoji)}</tg-emoji>'
        )
        position = match.end()

    parts.append(escape(data[position:]))
    return "".join(parts)


class _DescriptionHTMLParser(HTMLParser):
    """Escape arbitrary HTML; preserve only approved Telegram emoji tags."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.emoji_stack: list[bool] = []

    def handle_starttag(self, tag, attrs):
        if tag != "tg-emoji":
            self.parts.append(escape(self.get_starttag_text()))
            return

        valid = (
            not self.emoji_stack
            and len(attrs) == 1
            and attrs[0][0] == "emoji-id"
            and attrs[0][1] in PRODUCT_DESCRIPTION_EMOJIS
        )
        self.emoji_stack.append(valid)

        if valid:
            emoji_id = attrs[0][1]
            self.parts.append(f'<tg-emoji emoji-id="{emoji_id}">')

    def handle_startendtag(self, tag, attrs):
        self.parts.append(escape(self.get_starttag_text()))

    def handle_endtag(self, tag):
        if tag == "tg-emoji" and self.emoji_stack:
            if self.emoji_stack.pop():
                self.parts.append("</tg-emoji>")
            return

        self.parts.append(escape(f"</{tag}>"))

    def handle_data(self, data):
        # Avoid wrapping the fallback glyph inside an approved tag twice.
        if any(self.emoji_stack):
            self.parts.append(escape(data))
        else:
            self.parts.append(_render_text(data))


def render_product_description(value: str | None) -> str:
    """Escape arbitrary HTML and convert recognized plain emojis to custom ones."""
    parser = _DescriptionHTMLParser()
    parser.feed(value or "")
    parser.close()

    while parser.emoji_stack:
        if parser.emoji_stack.pop():
            parser.parts.append("</tg-emoji>")

    return "".join(parser.parts)
