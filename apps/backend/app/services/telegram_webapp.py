import hashlib
import hmac
import json
import time
from urllib.parse import parse_qsl


def validate_telegram_webapp_init_data(
    init_data: str,
    bot_token: str,
    max_age_seconds: int = 900,
) -> dict[str, int | str | None]:
    if not init_data or len(init_data) > 16384 or not bot_token:
        raise ValueError("Invalid Telegram initialization data")

    try:
        pairs = parse_qsl(
            init_data,
            keep_blank_values=True,
            strict_parsing=True,
            max_num_fields=64,
        )
    except ValueError as exc:
        raise ValueError("Malformed Telegram initialization data") from exc

    data: dict[str, str] = {}
    for key, value in pairs:
        if key in data:
            raise ValueError("Duplicate Telegram initialization field")
        data[key] = value

    supplied_hash = data.pop("hash", None)
    if (
        supplied_hash is None
        or len(supplied_hash) != 64
        or any(char not in "0123456789abcdefABCDEF" for char in supplied_hash)
    ):
        raise ValueError("Missing or invalid Telegram signature")

    data_check_string = "\n".join(
        f"{key}={value}" for key, value in sorted(data.items())
    )
    secret_key = hmac.new(
        b"WebAppData",
        bot_token.encode("utf-8"),
        hashlib.sha256,
    ).digest()
    expected_hash = hmac.new(
        secret_key,
        data_check_string.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()

    if not hmac.compare_digest(expected_hash, supplied_hash.lower()):
        raise ValueError("Invalid Telegram signature")

    try:
        auth_date = int(data["auth_date"])
    except (KeyError, ValueError) as exc:
        raise ValueError("Invalid Telegram authentication date") from exc

    now = int(time.time())
    if auth_date > now + 30 or now - auth_date > max_age_seconds:
        raise ValueError("Telegram authentication data has expired")

    try:
        user = json.loads(data["user"])
    except (KeyError, json.JSONDecodeError) as exc:
        raise TypeError("Invalid Telegram user data") from exc

    if not isinstance(user, dict):
        raise TypeError("Invalid Telegram user data")

    telegram_id = user.get("id")
    first_name = user.get("first_name")
    last_name = user.get("last_name")
    username = user.get("username")
    start_param = data.get("start_param")

    if (
        not isinstance(telegram_id, int)
        or isinstance(telegram_id, bool)
        or telegram_id <= 0
        or not isinstance(first_name, str)
        or not first_name.strip()
    ):
        raise ValueError("Telegram user identity is incomplete")

    full_name = first_name.strip()
    if isinstance(last_name, str) and last_name.strip():
        full_name = f"{full_name} {last_name.strip()}"

    return {
        "telegram_id": telegram_id,
        "full_name": full_name[:150],
        "telegram_username": (
            username[:64] if isinstance(username, str) and username else None
        ),
        "referral_code": (
            start_param[:64] if isinstance(start_param, str) and start_param else None
        ),
    }
