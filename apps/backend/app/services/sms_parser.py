"""Turn raw bank/wallet SMS text into structured data.

Pure functions: no database, no network. Every message format is therefore easy to unit-test,
and when a provider changes its wording you fix this one file and add a test.

Fail safe: anything that is not clearly an incoming payment is never reported as one.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from urllib.parse import parse_qs, urlparse

EAT = timezone(timedelta(hours=3))  # Ethiopia: UTC+3, no daylight saving

KIND_PAYMENT = "payment"            # a clearly recognised incoming credit
KIND_NOT_PAYMENT = "not_payment"    # a known provider's message that is not an incoming credit
KIND_UNRECOGNIZED = "unrecognized"  # not from a provider we know
KIND_FAILED = "failed"
KIND_OUTGOING_REVIEW = "outgoing_review"  # recognized outgoing debit; requires human review


@dataclass(frozen=True)
class ParsedPayment:
    method: str                              # "telebirr" | "cbe_birr" | "bank_transfer"
    amount: Decimal
    currency: str
    reference: str                           # normalized key (see normalize_reference)
    sender_name: str | None = None
    sender_phone: str | None = None
    sender_account_hint: str | None = None   # masked account as printed, e.g. "1**7537"
    occurred_at: datetime | None = None      # time printed inside the message, if any


@dataclass(frozen=True)
class ParseResult:
    kind: str
    provider: str | None = None
    payment: ParsedPayment | None = None
    detail: str | None = None


# ---------------------------------------------------------------- shared helpers
_URL = re.compile(r"^https?://", re.IGNORECASE)


def normalize_reference(value: str) -> str:
    """Canonical key for a transaction reference.

    Accepts a plain id ('dk91 wtnl4h') or a receipt link: the id is taken from the TID query
    parameter or else the last path segment, so customers can paste either.
    """
    value = value.strip()
    if _URL.match(value):
        parsed = urlparse(value)
        query = {k.lower(): v for k, v in parse_qs(parsed.query).items()}
        segments = [s for s in parsed.path.split("/") if s]
        if query.get("tid"):
            value = query["tid"][0]
        elif segments:
            value = segments[-1]
    return re.sub(r"\s+", "", value).upper()


def account_tail(value: str | None, n: int = 4) -> str | None:
    """Last n digits of an account number, also from masked text like '1**7537'."""
    digits = re.sub(r"\D", "", value or "")
    return digits[-n:] if len(digits) >= n else None


def _name_tokens(value: str | None) -> set[str]:
    return {t for t in re.split(r"[^a-z0-9]+", (value or "").lower()) if len(t) >= 3}


def names_overlap(a: str | None, b: str | None) -> bool:
    """True if the two names share at least one meaningful word (order/spelling of the rest ignored)."""
    ta, tb = _name_tokens(a), _name_tokens(b)
    return bool(ta and tb and ta & tb)


def _money(text: str) -> Decimal | None:
    try:
        return Decimal(text.replace(",", ""))
    except InvalidOperation:
        return None


def _clean(text: str | None) -> str | None:
    cleaned = " ".join((text or "").split())
    return cleaned or None


def _eat_datetime(date_text: str, time_text: str) -> datetime | None:
    try:
        day, month, year = date_text.split("/")
        year_num = int(year) + 2000 if len(year) == 2 else int(year)
        parts = [int(p) for p in time_text.split(":")]
        seconds = parts[2] if len(parts) > 2 else 0
        return datetime(year_num, int(month), int(day), parts[0], parts[1], seconds, tzinfo=EAT)
    except (ValueError, IndexError):
        return None


def _looks_like_credit(text: str) -> bool:
    return re.search(r"\breceived\b", text, re.IGNORECASE) is not None


def _synthetic_reference(text: str) -> str:
    """Stable fallback key for messages that carry no transaction id (used for de-duplication only)."""
    return "MSG-" + hashlib.sha256(text.encode()).hexdigest()[:16].upper()


# ---------------------------------------------------------------- CBE (bank transfer)
_CBE_BANK_OUTGOING_DEBIT = re.compile(
    r"\bA\s+debit\s+transaction\s+of\s+ETB\s*"
    r"(?P<amount>[\d,]+(?:\.\d+)?)\s+"
    r"has\s+occurred\s+on\s+your\s+account\b",
    re.IGNORECASE,
)

_CBE_BANK_RECEIVED = re.compile(
    r"received\s+ETB\s*(?P<amount>[\d,]+(?:\.\d+)?)\s+from\s+account\s+(?P<account>\S+)\s*"
    r"\((?P<name>.+?)\)\s*to\s+your\s+account",
    re.IGNORECASE | re.DOTALL,
)
_CBE_RECEIPT_LINK = re.compile(r"https?://[\w.-]*cbe\.com\.et/[^\s]+", re.IGNORECASE)


def _parse_cbe_bank(text: str) -> ParseResult:
    outgoing = _CBE_BANK_OUTGOING_DEBIT.search(text)
    if outgoing:
        return ParseResult(
            KIND_OUTGOING_REVIEW,
            "cbe_bank",
            detail=(
                "CBE Mobile Banking debit notification. "
                "The sender's debit alone does not confirm that the "
                "CBE Birr recipient was credited. Verify the receiver's "
                "CBE Birr credit notification and the customer's payment claim."
            ),
        )

    match = _CBE_BANK_RECEIVED.search(text)
    if not match:
        if _looks_like_credit(text):
            return ParseResult(KIND_FAILED, "cbe_bank", detail="Looks like an incoming CBE credit but the format was not recognised")
        return ParseResult(KIND_NOT_PAYMENT, "cbe_bank", detail="CBE message that is not an incoming credit")

    amount = _money(match["amount"])
    if amount is None or amount <= 0:
        return ParseResult(KIND_FAILED, "cbe_bank", detail="Could not read the amount")

    link = _CBE_RECEIPT_LINK.search(text)
    # This SMS has no transaction id; the receipt link token is the only unique key it carries.
    reference = normalize_reference(link.group(0).rstrip(".,);")) if link else _synthetic_reference(text)

    return ParseResult(
        KIND_PAYMENT,
        "cbe_bank",
        ParsedPayment(
            method="bank_transfer",
            amount=amount,
            currency="ETB",
            reference=reference,
            sender_name=_clean(match["name"]),
            sender_account_hint=match["account"],
        ),
    )


# ---------------------------------------------------------------- CBE Birr
_CBE_BIRR_RECEIVED = re.compile(
    r"you\s+received\s+(?P<amount>[\d,]+(?:\.\d+)?)\s*Br\.?\s+from\s+(?P<phone>\+?\d[\d ]{7,14}\d)\s*-\s*"
    r"(?P<name>.+?)\s+on\s+(?P<date>\d{2}/\d{2}/\d{2,4})\s+(?P<time>\d{2}:\d{2}(?::\d{2})?)\s*,?\s*"
    r"Txn\s*ID\s+(?P<txn>[A-Za-z0-9]+)",
    re.IGNORECASE | re.DOTALL,
)




# Newer CBE Birr notification:
# "Your CBE Birr account has been credited with 5.00Br.
#  from Sender Name on 18/11/26 23:54,Txn ID ABC123"
# This format does not include the sender's phone number.
_CBE_BIRR_CREDITED = re.compile(
    r"\byour\s+CBE\s+Birr\s+account\s+has\s+been\s+credited\s+with\s+"
    r"(?P<amount>[\d,]+(?:\.\d+)?)\s*Br\.?\s+from\s+"
    r"(?P<name>.+?)\s+on\s+"
    r"(?P<date>\d{2}/\d{2}/\d{2,4})\s+"
    r"(?P<time>\d{2}:\d{2}(?::\d{2})?)\s*,?\s*"
    r"Txn\s*ID\s+(?P<txn>[A-Za-z0-9]+)\b",
    re.IGNORECASE | re.DOTALL,
)

def _parse_cbe_birr(text: str) -> ParseResult:
    # Existing format: "You received ... from PHONE - NAME ..."
    match = _CBE_BIRR_RECEIVED.search(text)
    sender_phone = None

    # Newer format: "account has been credited with ... from NAME ..."
    if not match:
        match = _CBE_BIRR_CREDITED.search(text)

    if not match:
        if _looks_like_credit(text) or re.search(
            r"\bcredited\s+with\b", text, re.IGNORECASE
        ):
            return ParseResult(
                KIND_FAILED,
                "cbe_birr",
                detail="Looks like an incoming CBE Birr credit but the format was not recognised",
            )

        return ParseResult(
            KIND_NOT_PAYMENT,
            "cbe_birr",
            detail="CBE Birr message that is not an incoming credit",
        )

    amount = _money(match["amount"])

    if amount is None or amount <= 0:
        return ParseResult(
            KIND_FAILED,
            "cbe_birr",
            detail="Could not read the amount",
        )

    if "phone" in match.groupdict():
        sender_phone = re.sub(r"\s+", "", match["phone"])

    return ParseResult(
        KIND_PAYMENT,
        "cbe_birr",
        ParsedPayment(
            method="cbe_birr",
            amount=amount,
            currency="ETB",
            reference=normalize_reference(match["txn"]),
            sender_name=_clean(match["name"]),
            sender_phone=sender_phone,
            occurred_at=_eat_datetime(match["date"], match["time"]),
        ),
    )


# ---------------------------------------------------------------- telebirr
# Based on real "received" messages such as:
#   "You have received ETB 500.00 by transaction number DJO491ZPLI on 2026-10-24 13:40:05
#    from Commercial Bank of Ethiopia to your telebirr Account <own number> - <own name>."
# The source is an institution here (a bank), not a person, so there is no payer name or phone.
# The airtime message ("You have recharged ETB ... airtime") is money going OUT: not a credit.
# telebirr prints dates as yyyy-mm-dd in received messages but dd/mm/yyyy elsewhere; both are read.
# A wallet-to-wallet "from <person>" layout has not been seen yet; it is handled best-effort and
# anything unclear is stored as "failed" for review, never auto-verified.
_TB_AMOUNT = re.compile(r"you\s+have\s+received\s+(?:ETB\s*)?(?P<amount>[\d,]+(?:\.\d+)?)", re.IGNORECASE)
_TB_TXN = re.compile(r"transaction\s+(?:number|id|no\.?)\s+(?:is\s+)?(?P<txn>[A-Za-z0-9]{6,})", re.IGNORECASE)
_TB_FROM_TO_ACCOUNT = re.compile(r"\bfrom\s+(?P<who>.+?)\s+to\s+your\s+telebirr\s+account", re.IGNORECASE | re.DOTALL)
_TB_FROM_ON_DATE = re.compile(r"\bfrom\s+(?P<who>.+?)\s+on\s+\d", re.IGNORECASE | re.DOTALL)
_TB_WHEN_ISO = re.compile(r"(?P<y>\d{4})-(?P<m>\d{2})-(?P<d>\d{2})\s+(?P<time>\d{2}:\d{2}:\d{2})")
_TB_WHEN_DMY = re.compile(r"(?P<date>\d{2}/\d{2}/\d{4})\s+(?P<time>\d{2}:\d{2}:\d{2})")


def _telebirr_time(text: str) -> datetime | None:
    iso = _TB_WHEN_ISO.search(text)
    if iso:
        return _eat_datetime(f"{iso['d']}/{iso['m']}/{iso['y']}", iso["time"])
    dmy = _TB_WHEN_DMY.search(text)
    return _eat_datetime(dmy["date"], dmy["time"]) if dmy else None


def _parse_telebirr(text: str) -> ParseResult:
    match = _TB_AMOUNT.search(text)
    if not match:
        if _looks_like_credit(text):
            return ParseResult(KIND_FAILED, "telebirr", detail="Looks like an incoming telebirr credit but the format was not recognised")
        return ParseResult(KIND_NOT_PAYMENT, "telebirr", detail="telebirr message that is not an incoming credit")

    amount = _money(match["amount"])
    txn = _TB_TXN.search(text)
    if amount is None or amount <= 0 or not txn:
        return ParseResult(KIND_FAILED, "telebirr", detail="Incoming telebirr credit without a readable amount or transaction number")

    who_match = _TB_FROM_TO_ACCOUNT.search(text) or _TB_FROM_ON_DATE.search(text)
    name = phone = None
    if who_match:
        raw_who = who_match["who"]
        digits = re.search(r"\d{9,13}", raw_who)
        phone = digits.group(0) if digits else None
        name = _clean(re.sub(r"\(.*?\)", "", raw_who))

    return ParseResult(
        KIND_PAYMENT,
        "telebirr",
        ParsedPayment(
            method="telebirr",
            amount=amount,
            currency="ETB",
            reference=normalize_reference(txn["txn"]),
            sender_name=name,
            sender_phone=phone,
            occurred_at=_telebirr_time(text),
        ),
    )


# ---------------------------------------------------------------- dispatcher
def parse_sms(sender: str | None, body: str) -> ParseResult:
    text = (body or "").strip()
    if not text:
        return ParseResult(KIND_UNRECOGNIZED, detail="Empty message")

    # Order matters: CBE Birr messages also contain cbe.com.et links.
    if re.search(r"CBE\s*Birr", text, re.IGNORECASE):
        return _parse_cbe_birr(text)
    if re.search(r"Banking\s+with\s+CBE|\.cbe\.com\.et", text, re.IGNORECASE):
        return _parse_cbe_bank(text)
    if re.search(r"telebirr|ethio\s*telecom|transaction\s+number\s+is", text, re.IGNORECASE):
        return _parse_telebirr(text)
    return ParseResult(KIND_UNRECOGNIZED, detail="Sender or format not recognised")


# ---------------------------------------------------------------- reading what a CUSTOMER pastes
# A customer pastes the SMS from THEIR bank/wallet (a different text from the one the business
# phone receives), a receipt link, or just the transaction number. We only need the reference.
_RECEIPT_URL = re.compile(r"https?://[^\s]*(?:cbe\.com\.et|ethiotelecom\.et)[^\s]*", re.IGNORECASE)
_CBE_BANK_REFERENCE = re.compile(r"\b(?P<ref>FT[0-9A-Z]{8,})\b", re.IGNORECASE)
_REFERENCE_PATTERNS = [
    re.compile(r"transaction\s+(?:number|id|no\.?)(?:\s+is\s+|\s*[:#]\s*|\s+)(?P<ref>[A-Za-z0-9]{6,})", re.IGNORECASE),
    re.compile(r"\bTxn\s*ID(?:\s+is\s+|\s*[:#]\s*|\s+)(?P<ref>[A-Za-z0-9]{6,})", re.IGNORECASE),
    re.compile(
        r"\bRef(?:erence)?\.?(?:\s*(?:No\.?|Number|ID))?(?:\s+is\s+|\s*[:#]\s*)(?P<ref>[A-Za-z0-9]{6,})",
        re.IGNORECASE,
    ),
]


def extract_reference(
    text: str | None,
    *,
    prefer_cbe_bank: bool = False,
) -> str | None:
    """Best-effort transaction reference from customer-pasted text, or None if there isn't one."""
    value = (text or "").strip()
    if not value:
        return None

    # A Telebirr-to-CBE Bank message contains both DL and FT references.
    # Only prioritize FT when the receiving payment method is CBE Bank.
    if prefer_cbe_bank:
        bank_match = _CBE_BANK_REFERENCE.search(value)
        if bank_match:
            return normalize_reference(bank_match["ref"])

    link = _RECEIPT_URL.search(value)
    if link:
        reference = normalize_reference(link.group(0).rstrip(".,);"))
        if reference:
            return reference

    for pattern in _REFERENCE_PATTERNS:
        match = pattern.search(value)
        if match:
            return normalize_reference(match["ref"])

    # Just the id on its own, e.g. "DK91WTNL4H"
    if re.fullmatch(r"[A-Za-z0-9-]{6,40}", value):
        return normalize_reference(value)
    return None
