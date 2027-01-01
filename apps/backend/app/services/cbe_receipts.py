"""CBE public receipt lookup and strict response validation."""

import asyncio
import json
import logging
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from urllib.parse import urlparse

import httpx

logger = logging.getLogger(__name__)

CBE_RECEIPT_ENDPOINT = (
    "https://mbreciept.cbe.com.et/api/receipt/"
)
CBE_RECEIPT_HOST = "mbreciept.cbe.com.et"

RECEIPT_ID_PATTERN = re.compile(r"^v2-[A-Za-z0-9]{10,100}$")
TRANSACTION_ID_PATTERN = re.compile(r"^FT[0-9A-Z]{8,30}$")


class CBEReceiptError(Exception):
    """Base error for an unusable CBE receipt."""


@dataclass(frozen=True)
class CBEReceiptEvidence:
    source_receipt_id: str | None
    status: str | None
    verified: bool
    recipient_matches: bool | None
    credit_account_hint: str | None
    admin_note: str | None


class CBEReceiptUnavailable(CBEReceiptError):
    """CBE could not be reached or returned an unsuccessful response."""


class CBEReceiptInvalid(CBEReceiptError):
    """The receipt is malformed or does not contain valid transaction data."""


@dataclass(frozen=True)
class CBEReceipt:
    receipt_id: str
    transaction_id: str
    status: str
    amount_credited: Decimal
    currency: str
    debit_account: str
    credit_account: str
    debit_account_holder: str | None
    credit_account_holder: str | None
    occurred_at: datetime | None


def extract_cbe_receipt_id(value: str) -> str:
    """Accept a CBE receipt URL or its v2 token, never an arbitrary URL."""
    value = value.strip()

    if value.startswith(("https://", "http://")):
        parsed = urlparse(value)

        if parsed.scheme != "https" or parsed.netloc.lower() != CBE_RECEIPT_HOST:
            raise CBEReceiptInvalid("This is not a valid CBE receipt URL")

        if parsed.query or parsed.fragment:
            raise CBEReceiptInvalid("Unexpected data in the CBE receipt URL")

        parts = [part for part in parsed.path.split("/") if part]
        if len(parts) != 1:
            raise CBEReceiptInvalid("Invalid CBE receipt URL path")

        value = parts[0]

    if not RECEIPT_ID_PATTERN.fullmatch(value):
        raise CBEReceiptInvalid("Invalid CBE receipt identifier")

    return value


EAT = timezone(timedelta(hours=3))


def _parse_receipt(data: object, receipt_id: str) -> CBEReceipt:
    if not isinstance(data, dict):
        raise CBEReceiptInvalid("CBE returned an invalid receipt response")

    payment = data.get("payment")
    if not isinstance(payment, dict):
        raise CBEReceiptInvalid("CBE receipt has no payment details")

    transaction_id = payment.get("referenceNo")
    status = payment.get("status")
    amount_text = payment.get("amount")
    debit_account = payment.get("payerAccount")
    credit_account = payment.get("receiverAccount")

    if (
        not isinstance(transaction_id, str)
        or not TRANSACTION_ID_PATTERN.fullmatch(transaction_id)
    ):
        raise CBEReceiptInvalid("CBE receipt has an invalid transaction reference")

    if not isinstance(status, str) or not status.strip():
        raise CBEReceiptInvalid("CBE receipt has no transaction status")

    if not isinstance(debit_account, str) or not debit_account.strip():
        raise CBEReceiptInvalid("CBE receipt has no payer account")

    if not isinstance(credit_account, str) or not credit_account.strip():
        raise CBEReceiptInvalid("CBE receipt has no receiver account")

    if not isinstance(amount_text, str):
        raise CBEReceiptInvalid("CBE receipt has an invalid credited amount")

    amount_match = re.fullmatch(
        r"\s*([0-9]+(?:\.[0-9]+)?)\s+([A-Za-z]{3})\s*",
        amount_text,
    )
    if not amount_match:
        raise CBEReceiptInvalid("CBE receipt has an invalid credited amount")

    try:
        amount = Decimal(amount_match.group(1))
    except InvalidOperation:
        raise CBEReceiptInvalid("CBE receipt has an invalid credited amount") from None

    if not amount.is_finite() or amount <= 0:
        raise CBEReceiptInvalid("CBE receipt has an invalid credited amount")

    currency = amount_match.group(2).upper()

    occurred_at = None
    date_text = payment.get("dateTime")
    if date_text is not None:
        if not isinstance(date_text, str) or not date_text.strip():
            raise CBEReceiptInvalid("CBE receipt has an invalid transaction timestamp")

        try:
            occurred_at = datetime.strptime(
                date_text.strip(),
                "%b %d, %Y, %I:%M %p",
            ).replace(tzinfo=EAT)
        except ValueError:
            raise CBEReceiptInvalid(
                "CBE receipt has an invalid transaction timestamp"
            ) from None

    debit_holder = payment.get("payer")
    credit_holder = payment.get("receiver")

    return CBEReceipt(
        receipt_id=receipt_id,
        transaction_id=transaction_id,
        status=status.strip().upper(),
        amount_credited=amount,
        currency=currency,
        debit_account=debit_account.strip(),
        credit_account=credit_account.strip(),
        debit_account_holder=debit_holder if isinstance(debit_holder, str) else None,
        credit_account_holder=credit_holder if isinstance(credit_holder, str) else None,
        occurred_at=occurred_at,
    )

MAX_CBE_RECEIPT_RESPONSE_BYTES = 64 * 1024


async def fetch_cbe_receipt(value: str) -> CBEReceipt:
    """Fetch and validate a bounded JSON receipt with one transient retry."""
    receipt_id = extract_cbe_receipt_id(value)

    headers = {
        "Accept": "application/json",
    }

    body = bytearray()
    retryable_statuses = {502, 503, 504}

    try:
        for attempt in range(2):
            try:
                async with (
                    httpx.AsyncClient(timeout=15.0, follow_redirects=False) as client,
                    client.stream(
                        "GET",
                        f"{CBE_RECEIPT_ENDPOINT}{receipt_id}",
                        headers=headers,
                    ) as response,
                ):
                    response.raise_for_status()

                    content_type = response.headers.get("content-type", "")
                    media_type = content_type.split(";", 1)[0].strip().lower()
                    if not (
                        media_type == "application/json"
                        or (
                            media_type.startswith("application/")
                            and media_type.endswith("+json")
                        )
                    ):
                        raise CBEReceiptInvalid(
                            "CBE receipt service returned a non-JSON response"
                        )

                    content_length = response.headers.get("content-length")
                    if content_length is not None:
                        try:
                            declared_size = int(content_length)
                        except ValueError:
                            raise CBEReceiptInvalid(
                                "CBE receipt service returned an invalid response size"
                            ) from None

                        if (
                            declared_size < 0
                            or declared_size > MAX_CBE_RECEIPT_RESPONSE_BYTES
                        ):
                            raise CBEReceiptInvalid(
                                "CBE receipt response exceeds the allowed size"
                            )

                    body.clear()
                    async for chunk in response.aiter_bytes():
                        body.extend(chunk)
                        if len(body) > MAX_CBE_RECEIPT_RESPONSE_BYTES:
                            raise CBEReceiptInvalid(
                                "CBE receipt response exceeds the allowed size"
                            )

                break

            except httpx.HTTPStatusError as exc:
                if exc.response.status_code in retryable_statuses and attempt == 0:
                    logger.warning(
                        "CBE receipt lookup temporarily failed: status_code=%s; retrying once",
                        exc.response.status_code,
                    )
                    await asyncio.sleep(0.5)
                    continue

                logger.warning(
                    "CBE receipt lookup failed: category=http_status status_code=%s",
                    exc.response.status_code,
                )
                raise CBEReceiptUnavailable(
                    "CBE receipt service is temporarily unavailable"
                ) from None

            except httpx.TransportError as exc:
                if attempt == 0:
                    logger.warning(
                        "CBE receipt lookup encountered a transient network error: "
                        "error_type=%s; retrying once",
                        type(exc).__name__,
                    )
                    await asyncio.sleep(0.5)
                    continue

                logger.warning(
                    "CBE receipt lookup failed: category=network_error error_type=%s",
                    type(exc).__name__,
                )
                raise CBEReceiptUnavailable(
                    "CBE receipt service is temporarily unavailable"
                ) from None

        data = json.loads(body)

    except CBEReceiptInvalid:
        raise
    except (ValueError, UnicodeDecodeError) as exc:
        logger.warning(
            "CBE receipt lookup failed: category=invalid_response error_type=%s",
            type(exc).__name__,
        )
        raise CBEReceiptUnavailable(
            "CBE receipt service is temporarily unavailable"
        ) from None

    return _parse_receipt(data, receipt_id)

def extract_cbe_receipt_id_from_text(text: str) -> str | None:
    """Extract a receipt ID only from CBE's known receipt-link host."""
    match = re.search(
        r"https://mbreciept\.cbe\.com\.et/(v2-[A-Za-z0-9]{10,100})(?![A-Za-z0-9])",
        text or "",
        re.IGNORECASE,
    )
    if not match:
        return None

    try:
        return extract_cbe_receipt_id(match.group(0))
    except ValueError:
        return None



def match_cbe_recipient(
    masked_account: str,
    account_holder: str | None,
    configured_account: str,
    configured_account_name: str,
) -> bool:
    """Confirm a CBE recipient using both the visible account tail and full name."""
    configured_digits = re.sub(r"\D", "", configured_account or "")
    displayed = (masked_account or "").strip()
    tail_match = re.search(r"(\d{4})\s*$", displayed)

    if (
        len(configured_digits) < 4
        or tail_match is None
        or not configured_digits.endswith(tail_match.group(1))
    ):
        return False

    def name_tokens(value: str | None) -> tuple[str, ...]:
        return tuple(sorted(re.findall(r"[a-z0-9]+", (value or "").casefold())))

    receipt_name = name_tokens(account_holder)
    configured_name = name_tokens(configured_account_name)

    return bool(receipt_name and configured_name and receipt_name == configured_name)

def match_cbe_account(masked_account: str, configured_account: str) -> bool | None:
    """
    Compare CBE's displayed recipient account with our configured account.

    True: enough visible digits match.
    False: visible digits prove it is a different account.
    None: the receipt does not expose enough information to confirm.
    """
    configured = re.sub(r"\D", "", configured_account or "")
    displayed = (masked_account or "").strip()

    if not configured or not displayed:
        return None

    if re.fullmatch(r"\d+", displayed):
        return configured == displayed

    prefix_tail = re.fullmatch(r"(\d+)[*xX•\s-]+(\d{4})", displayed)
    if prefix_tail:
        prefix, tail = prefix_tail.groups()
        return configured.startswith(prefix) and configured.endswith(tail)

    tail_only = re.fullmatch(r"[*xX•\s-]+(\d{4})", displayed)
    if tail_only:
        return False if not configured.endswith(tail_only.group(1)) else None

    return None
