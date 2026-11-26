import pytest
from pydantic import ValidationError

from app.schemas.order import PaymentClaimIn
from app.schemas.payment import BankTransactionIn, ReceivingAccountCreate


def test_payment_claim_schema_rejects_wallet():
    with pytest.raises(ValidationError, match="wallet payment endpoint"):
        PaymentClaimIn.model_validate({
            "telegram_id": 1001,
            "method": "wallet",
        })


def test_receiving_account_schema_rejects_wallet():
    with pytest.raises(ValidationError, match="receiving-account payment method"):
        ReceivingAccountCreate.model_validate({
            "method": "wallet",
            "label": "Test account",
            "account_name": "Test",
            "account_number": "123456789",
        })


def test_bank_transaction_schema_rejects_wallet():
    with pytest.raises(ValidationError, match="do not create bank transactions"):
        BankTransactionIn.model_validate({
            "method": "wallet",
            "reference": "TEST1234",
            "amount": "10.00",
            "received_at": "2026-11-26T14:30:00+03:00",
            "raw_message": "Test wallet transaction",
        })
