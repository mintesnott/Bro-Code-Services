import re


_PHONE_PATTERNS = {
    "phone_number": r"(?:(?:\+2519|2519|09)|(?:\+2517|2517|07))\d{8}",
    "customer_phone": r"(?:(?:\+2519|2519|09)|(?:\+2517|2517|07))\d{8}",
    "ethio_telecom_phone_number": r"(?:\+2519|2519|09)\d{8}",
    "safaricom_phone_number": r"(?:\+2517|2517|07)\d{8}",
}

_PHONE_FIELD_ALIASES = {
    "phone_number": {
        "phone", "phonenumber", "mobile", "mobilenumber",
    },
    "safaricom_phone_number": {
        "safaricom", "safaricomphone", "safaricomphonenumber",
        "safaricomnumber",
    },
    "recipient_phone": {
        "recipientphone", "recipientphonenumber",
    },
}


def phone_input_kind(key: str, field_type: str | None = None) -> str | None:
    """Resolve a declared product input field to its phone-validation kind."""
    normalized_type = (field_type or "").strip().lower()
    if normalized_type == "phone":
        return "phone_number"
    if normalized_type in _PHONE_PATTERNS:
        return normalized_type

    normalized_key = re.sub(r"[^a-z0-9]", "", key.lower())
    for kind, aliases in _PHONE_FIELD_ALIASES.items():
        if normalized_key in aliases:
            return "phone_number" if kind == "recipient_phone" else kind
    return None


def ethiopian_phone_network(value: str) -> str | None:
    """Identify the Ethiopian mobile network from a supported phone prefix."""
    if re.match(r"^(?:\+2519|2519|09)", value):
        return "Ethio Telecom"
    if re.match(r"^(?:\+2517|2517|07)", value):
        return "Safaricom"
    return None


def valid_ethiopian_phone(value: str, kind: str) -> bool:
    """Validate an Ethiopian phone number using the existing bot rules."""
    pattern = _PHONE_PATTERNS.get(kind)
    return bool(pattern and re.fullmatch(pattern, value))
