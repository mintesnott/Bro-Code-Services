import hashlib
import re

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models import BankTransaction, Device, DeviceMessage, MessageStatus, PaymentMethod
from app.schemas.payment import BankTransactionIn, SmsIn, SmsResult
from app.services.payments import ingest_transaction
from app.services.sms_parser import (
    KIND_FAILED, KIND_NOT_PAYMENT, KIND_PAYMENT, KIND_UNRECOGNIZED, parse_sms,
)

_KIND_TO_STATUS = {
    KIND_PAYMENT: MessageStatus.PAYMENT,
    KIND_NOT_PAYMENT: MessageStatus.NOT_PAYMENT,
    KIND_UNRECOGNIZED: MessageStatus.UNRECOGNIZED,
    KIND_FAILED: MessageStatus.FAILED,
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
    if status in (MessageStatus.PAYMENT, MessageStatus.FAILED):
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
        tx_in = BankTransactionIn(
            method=PaymentMethod(parsed_payment.method),
            reference=parsed_payment.reference,
            amount=parsed_payment.amount,
            currency=parsed_payment.currency,
            sender_name=parsed_payment.sender_name,
            sender_phone=parsed_payment.sender_phone,
            sender_account_hint=parsed_payment.sender_account_hint,
            received_at=payload.received_at,
            occurred_at=parsed_payment.occurred_at,
            raw_message=payload.body,
        )
        tx, tx_duplicate = await ingest_transaction(db, device, tx_in)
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
