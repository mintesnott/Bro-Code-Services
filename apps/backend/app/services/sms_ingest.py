import hashlib
import re

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models import (
    BankTransaction,
    Device,
    DeviceMessage,
    MessageStatus,
    PaymentMethod,
    ReceivingAccount,
)
from app.schemas.payment import BankTransactionIn, SmsIn, SmsResult
from app.services.cbe_receipts import (
    CBEReceiptError,
    CBEReceiptInvalid,
    CBEReceiptUnavailable,
    extract_cbe_receipt_id_from_text,
    fetch_cbe_receipt,
    match_cbe_account,
)
from app.services.payments import ingest_transaction
from app.services.sms_parser import (
    KIND_FAILED,
    KIND_NOT_PAYMENT,
    KIND_OUTGOING_REVIEW,
    KIND_PAYMENT,
    KIND_UNRECOGNIZED,
    account_tail,
    names_overlap,
    parse_sms,
)

_KIND_TO_STATUS = {
    KIND_PAYMENT: MessageStatus.PAYMENT,
    KIND_NOT_PAYMENT: MessageStatus.NOT_PAYMENT,
    KIND_UNRECOGNIZED: MessageStatus.UNRECOGNIZED,
    KIND_FAILED: MessageStatus.FAILED,
    KIND_OUTGOING_REVIEW: MessageStatus.OUTGOING_REVIEW,
}


def _norm(value: str | None) -> str:
    """'+251948113237', '251948113237' and '0948113237' are the same number."""
    cleaned = re.sub(r"[\s-]", "", value or "").lower()
    if cleaned.startswith("+251"):
        return "0" + cleaned[4:]
    if cleaned.startswith("251") and len(cleaned) == 12:
        return "0" + cleaned[3:]
    return cleaned

def _allowed_senders() -> set[str]:
    return {_norm(s) for s in settings.SMS_ALLOWED_SENDERS.split(",") if s.strip()}


def _stored_body(status: MessageStatus, body: str) -> str | None:
    """Keep only what an admin may need, and as little personal data as possible."""
    if status in (
        MessageStatus.PAYMENT,
        MessageStatus.FAILED,
        MessageStatus.OUTGOING_REVIEW,
    ):
        return body
    if status == MessageStatus.UNRECOGNIZED:
        return re.sub(r"\d{4,}", "[#]", body)  # redact OTP codes and long numbers
    return None  # known non-payment messages: nothing is kept


async def _existing_result(db: AsyncSession, message: DeviceMessage) -> SmsResult:
    tx = await db.get(BankTransaction, message.bank_transaction_id) if message.bank_transaction_id else None
    return SmsResult(
        message_id=message.id,
        status=message.status,
        duplicate=True,
        transaction_id=tx.id if tx else None,
        transaction_status=tx.status if tx else None,
    )


async def _cbe_receipt_evidence(
    db: AsyncSession,
    device: Device,
    parsed_payment,
    message_body: str,
) -> tuple[str, object, dict]:
    """Build trusted CBE evidence from the receipt and independently received SMS."""
    receipt_id = extract_cbe_receipt_id_from_text(message_body)

    evidence = {
        "source_receipt_id": receipt_id,
        "cbe_status": None,
        "cbe_verified": False,
        "cbe_recipient_matches": None,
        "cbe_credit_account_hint": None,
        "admin_note": None,
    }

    if not receipt_id:
        evidence["admin_note"] = "CBE receipt link is missing; manual verification required"
        return parsed_payment.reference, parsed_payment.occurred_at, evidence

    try:
        receipt = await fetch_cbe_receipt(receipt_id)
    except CBEReceiptUnavailable:
        evidence["admin_note"] = "CBE receipt service unavailable; manual verification required"
        return parsed_payment.reference, parsed_payment.occurred_at, evidence
    except CBEReceiptInvalid as exc:
        evidence["admin_note"] = f"CBE receipt invalid: {str(exc)[:350]}"
        return parsed_payment.reference, parsed_payment.occurred_at, evidence
    except CBEReceiptError:
        evidence["admin_note"] = "CBE receipt could not be verified; manual review required"
        return parsed_payment.reference, parsed_payment.occurred_at, evidence

    evidence["source_receipt_id"] = receipt.receipt_id
    evidence["cbe_status"] = receipt.status
    evidence["cbe_credit_account_hint"] = receipt.credit_account

    problems = []

    if receipt.status != "COMPLETED":
        problems.append(f"CBE transaction status is {receipt.status}")

    if receipt.currency != "ETB":
        problems.append(f"CBE receipt currency is {receipt.currency}, not ETB")

    if receipt.amount_credited != parsed_payment.amount:
        problems.append("CBE credited amount does not match the SMS amount")

    sms_sender_tail = account_tail(parsed_payment.sender_account_hint)
    receipt_sender_tail = account_tail(receipt.debit_account)
    if not sms_sender_tail or not receipt_sender_tail:
        problems.append("Sender account could not be confirmed from the SMS and receipt")
    elif sms_sender_tail != receipt_sender_tail:
        problems.append("CBE sender account does not match the SMS sender account")

    if not parsed_payment.sender_name or not receipt.debit_account_holder:
        problems.append("Sender name is missing from the SMS or CBE receipt")
    elif not names_overlap(parsed_payment.sender_name, receipt.debit_account_holder):
        problems.append("CBE sender name does not match the SMS sender name")

    receiving_accounts = list((await db.scalars(
        select(ReceivingAccount).where(
            ReceivingAccount.method == PaymentMethod.BANK_TRANSFER,
            ReceivingAccount.is_active.is_(True),
        )
    )).all())

    if not receiving_accounts:
        evidence["cbe_recipient_matches"] = None
        evidence["receiving_account_id"] = None
        problems.append("No active CBE Bank receiving account is configured")
    else:
        matches = [
            account
            for account in receiving_accounts
            if match_cbe_account(receipt.credit_account, account.account_number) is True
        ]
        uncertain = any(
            match_cbe_account(receipt.credit_account, account.account_number) is None
            for account in receiving_accounts
        )

        if len(matches) == 1 and not uncertain:
            evidence["cbe_recipient_matches"] = True
            evidence["receiving_account_id"] = matches[0].id
        elif len(matches) > 1 or uncertain:
            evidence["cbe_recipient_matches"] = None
            evidence["receiving_account_id"] = None
            problems.append("CBE recipient account matches multiple accounts or cannot be uniquely confirmed")
        else:
            evidence["cbe_recipient_matches"] = False
            evidence["receiving_account_id"] = None
            problems.append("CBE receipt recipient does not match any active receiving account")

    evidence["cbe_verified"] = not problems
    evidence["admin_note"] = "; ".join(problems) if problems else None

    return receipt.transaction_id, receipt.occurred_at or parsed_payment.occurred_at, evidence


async def handle_sms(db: AsyncSession, device: Device, payload: SmsIn) -> SmsResult:
    allowed = _allowed_senders()
    if allowed and _norm(payload.sender) not in allowed:
        # Rejected before anything is stored: unapproved senders leave no trace on the server.
        raise HTTPException(403, "SMS sender is not on the allowed list")

    device_id = device.id
    dedupe = hashlib.sha256(
        "|".join([str(device_id), payload.sender or "", payload.received_at.isoformat(), payload.body]).encode()
    ).hexdigest()

    existing = await db.scalar(select(DeviceMessage).where(DeviceMessage.dedupe_hash == dedupe))
    if existing:
        return await _existing_result(db, existing)

    parsed = parse_sms(payload.sender, payload.body)
    status = _KIND_TO_STATUS[parsed.kind]

    if parsed.kind == KIND_NOT_PAYMENT:
        return SmsResult(
            message_id=None,
            status=MessageStatus.NOT_PAYMENT,
            duplicate=False,
        )

    message = DeviceMessage(
        device_id=device_id,
        sender=payload.sender,
        received_at=payload.received_at,
        dedupe_hash=dedupe,
        status=status,
        provider=parsed.provider,
        detail=parsed.detail,
        body=_stored_body(status, payload.body),
    )
    db.add(message)
    try:
        await db.commit()
    except IntegrityError:  # the same SMS arrived twice at once
        await db.rollback()
        existing = await db.scalar(select(DeviceMessage).where(DeviceMessage.dedupe_hash == dedupe))
        if existing is None:
            raise
        return await _existing_result(db, existing)
    message_id = message.id

    if parsed.kind != KIND_PAYMENT:
        return SmsResult(message_id=message_id, status=status, duplicate=False)

    parsed_payment = parsed.payment
    try:
        reference = parsed_payment.reference
        occurred_at = parsed_payment.occurred_at
        cbe_evidence = None

        if parsed_payment.method == "bank_transfer":
            reference, occurred_at, cbe_evidence = await _cbe_receipt_evidence(
                db, device, parsed_payment, payload.body
            )

        tx_in = BankTransactionIn(
            method=PaymentMethod(parsed_payment.method),
            reference=reference,
            amount=parsed_payment.amount,
            currency=parsed_payment.currency,
            sender_name=parsed_payment.sender_name,
            sender_phone=parsed_payment.sender_phone,
            sender_account_hint=parsed_payment.sender_account_hint,
            received_at=payload.received_at,
            occurred_at=occurred_at,
            raw_message=payload.body,
        )
        tx, tx_duplicate = await ingest_transaction(
            db, device, tx_in, cbe_evidence=cbe_evidence
        )
    except (ValidationError, HTTPException) as exc:
        reason = "; ".join(e["msg"] for e in exc.errors()) if isinstance(exc, ValidationError) else str(exc.detail)
        await db.execute(
            update(DeviceMessage)
            .where(DeviceMessage.id == message_id)
            .values(status=MessageStatus.FAILED, detail=reason[:500])
        )
        await db.commit()
        if isinstance(exc, HTTPException):
            raise
        return SmsResult(message_id=message_id, status=MessageStatus.FAILED, duplicate=False)

    await db.execute(
        update(DeviceMessage).where(DeviceMessage.id == message_id).values(bank_transaction_id=tx.id)
    )
    await db.commit()
    return SmsResult(
        message_id=message_id,
        status=status,
        duplicate=tx_duplicate,
        transaction_id=tx.id,
        transaction_status=tx.status,
    )
