from datetime import datetime
from decimal import Decimal

from app.services.sms_parser import (
    EAT,
    KIND_FAILED,
    KIND_NOT_PAYMENT,
    KIND_PAYMENT,
    KIND_UNRECOGNIZED,
    account_tail,
    extract_reference,
    names_overlap,
    normalize_reference,
    parse_sms,
)
from tests import sms_samples as S


# ---------------------------------------------------------------- CBE bank
def test_cbe_bank_received():
    r = parse_sms("CBE", S.cbe_bank(amount="3,000.00", account="1**7537", name="Abebe W/hawariat Tesfaye"))
    assert r.kind == KIND_PAYMENT and r.provider == "cbe_bank"
    p = r.payment
    assert p.method == "bank_transfer"
    assert p.amount == Decimal("3000.00") and p.currency == "ETB"
    assert p.sender_account_hint == "1**7537"
    assert p.sender_name == "Abebe W/hawariat Tesfaye"
    assert p.reference == "V2-ABCD1234EFGH5678IJKL"   # receipt token: the only unique key in this SMS
    assert p.occurred_at is None                         # this SMS carries no timestamp


def test_cbe_bank_without_receipt_link_gets_a_stable_synthetic_reference():
    text = S.cbe_bank().split("https://mbreciept")[0]
    a, b = parse_sms("CBE", text), parse_sms("CBE", text)
    assert a.kind == KIND_PAYMENT
    assert a.payment.reference.startswith("MSG-") and a.payment.reference == b.payment.reference



def test_cbe_mobile_banking_outgoing_debit_requires_admin_review():
    from app.services.sms_parser import KIND_OUTGOING_REVIEW

    message = (
        "Dear Test Sender A debit transaction of ETB 5.00 has occurred "
        "on your account 1**8219. Service charge of ETB 0.00 and VAT(15%) "
        "of ETB 0.00 and Disaster Recovery(5%) of 0.00 with total of "
        "ETB 5.00. Your current balance is ETB 125,816.54. "
        "Thanks for Banking with CBE. "
        "https://mbreciept.cbe.com.et/v2-aBcD1234eFgH5678iJkL"
    )

    result = parse_sms("CBE", message)

    assert result.kind == KIND_OUTGOING_REVIEW
    assert result.provider == "cbe_bank"
    assert result.payment is None
    assert "does not confirm" in result.detail


def test_unrelated_cbe_transfer_notification_remains_not_payment():
    message = (
        "Dear Test Owner You have transfered ETB 100.00 "
        "to account 1**1111. Thanks for Banking with CBE."
    )
    assert parse_sms("CBE", message).kind == KIND_NOT_PAYMENT

def test_cbe_bank_message_that_is_not_a_credit():
    r = parse_sms("CBE", "Dear Test Owner You have transfered ETB 100.00 to account 1**1111. Thanks for Banking with CBE.")
    assert r.kind == KIND_NOT_PAYMENT


def test_cbe_bank_credit_in_an_unknown_layout_is_failed_not_guessed():
    r = parse_sms("CBE", "You have received ETB 5.00 from someone. Thanks for Banking with CBE.")
    assert r.kind == KIND_FAILED


# ---------------------------------------------------------------- CBE Birr
def test_cbe_birr_credited_notification_without_sender_phone():
    message = (
        "Dear MINTESNOT, your CBE Birr account has been credited with "
        "5.00Br. from Bezawit Sebsbe Wolde on 18/11/26 23:54,"
        "Txn ID DKI91VSM7O1. Your balance is 3,513.24Br. Thank you!"
    )

    result = parse_sms("CBE Birr", message)

    assert result.kind == KIND_PAYMENT
    assert result.provider == "cbe_birr"

    payment = result.payment
    assert payment is not None
    assert payment.method == "cbe_birr"
    assert payment.amount == Decimal("5.00")
    assert payment.currency == "ETB"
    assert payment.reference == "DKI91VSM7O1"
    assert payment.sender_name == "Bezawit Sebsbe Wolde"
    assert payment.sender_phone is None
    assert payment.occurred_at == datetime(2026, 11, 18, 23, 54, tzinfo=EAT)


def test_cbe_birr_received():
    r = parse_sms("CBEBirr", S.cbe_birr(amount="1,600.00", txn="DJK12AB345C", name="abebe kebede tesfaye", phone="0911000001"))
    assert r.kind == KIND_PAYMENT and r.provider == "cbe_birr"
    p = r.payment
    assert p.method == "cbe_birr" and p.amount == Decimal("1600.00")
    assert p.reference == "DJK12AB345C"
    assert p.sender_phone == "0911000001" and p.sender_name == "abebe kebede tesfaye"
    assert p.occurred_at == datetime(2026, 10, 24, 20, 53, tzinfo=EAT)


def test_cbe_birr_message_that_is_not_a_credit():
    r = parse_sms("CBEBirr", "Dear TESTOWNER, your CBE Birr PIN was changed successfully.")
    assert r.kind == KIND_NOT_PAYMENT


# ---------------------------------------------------------------- telebirr
def test_telebirr_received_from_a_bank():
    r = parse_sms("127", S.telebirr_received(amount="1,000.00", txn="DKX12ABC3D", when="2026-11-03 17:13:40"))
    assert r.kind == KIND_PAYMENT and r.provider == "telebirr"
    p = r.payment
    assert p.method == "telebirr" and p.amount == Decimal("1000.00")
    assert p.reference == "DKX12ABC3D"
    assert p.sender_name == "Commercial Bank of Ethiopia"   # an institution, not a person
    assert p.sender_phone is None                            # the owner's own number must not leak in
    assert p.occurred_at == datetime(2026, 11, 3, 17, 13, 40, tzinfo=EAT)


def test_telebirr_airtime_recharge_is_money_out_and_never_a_payment():
    r = parse_sms("127", S.telebirr_recharge())
    assert r.kind == KIND_NOT_PAYMENT and r.payment is None


def test_telebirr_credit_without_a_transaction_number_is_failed():
    r = parse_sms("127", "Dear X, You have received ETB 5.00 from somebody. Thank you for using telebirr")
    assert r.kind == KIND_FAILED


# ---------------------------------------------------------------- everything else
def test_unknown_messages_are_unrecognized():
    assert parse_sms("MTN", "Win a free phone now!").kind == KIND_UNRECOGNIZED
    assert parse_sms("CBE", S.OTP).kind == KIND_UNRECOGNIZED
    assert parse_sms("CBE", "   ").kind == KIND_UNRECOGNIZED


def test_a_forged_looking_message_without_provider_markers_is_not_a_payment():
    assert parse_sms("X", "You have received ETB 5000.00 from account 1**1111 (Boss)").kind == KIND_UNRECOGNIZED


# ---------------------------------------------------------------- helpers
def test_normalize_reference_accepts_ids_and_receipt_links():
    assert normalize_reference("  dk91 wtnl4h ") == "DK91WTNL4H"
    assert normalize_reference("https://transactioninfo.ethiotelecom.et/receipt/DK91WTNL4H") == "DK91WTNL4H"
    assert normalize_reference("https://cbepay1.cbe.com.et/aureceipt?TID=DJK12AB345C&PH=0900000000") == "DJK12AB345C"
    assert normalize_reference("https://mbreciept.cbe.com.et/v2-aBcD1234eFgH5678iJkL") == "V2-ABCD1234EFGH5678IJKL"


def test_account_tail_works_on_masked_and_full_numbers():
    assert account_tail("1**7537") == "7537"
    assert account_tail("1000123457537") == "7537"
    assert account_tail("7537") == "7537"
    assert account_tail("12") is None and account_tail(None) is None


def test_names_overlap_needs_a_shared_meaningful_word():
    assert names_overlap("Abebe Tesfaye", "Abebe W/hawariat Kebede Tesfaye")
    assert not names_overlap("Abebe Tesfaye", "Yonas Yirga")
    assert not names_overlap(None, "Abebe") and not names_overlap("", "")


# ---------------------------------------------------------------- reading customer-pasted text
def test_extract_reference_from_pasted_sms_text():
    assert extract_reference("Your transaction number is DK91WTNL4H. Your current balance is ETB 104.66.") == "DK91WTNL4H"
    assert extract_reference(S.telebirr_received(txn="DKX12ABC3D")) == "DKX12ABC3D"
    assert extract_reference("Ref No: FT26123ABCDE sent to Abebe") == "FT26123ABCDE"
    assert extract_reference("you paid. Txn ID: DJK12AB345C ok") == "DJK12AB345C"


def test_extract_reference_prefers_a_receipt_link_and_accepts_a_bare_id():
    assert extract_reference(S.cbe_birr(txn="DJK12AB345C")) == "DJK12AB345C"
    assert extract_reference("https://transactioninfo.ethiotelecom.et/receipt/DK91WTNL4H") == "DK91WTNL4H"
    assert extract_reference("  dk91wtnl4h ") == "DK91WTNL4H"
    assert extract_reference("DJO-491-ZPLI") == "DJO-491-ZPLI"


def test_extract_reference_prefers_cbe_bank_reference_in_full_telebirr_sms():
    message = (
        "You have transferred ETB 5.00 successfully. "
        "Your telebirr transaction number is DL372T7U59 and "
        "your bank transaction number is FT26337NMLD8. "
        "Receipt: https://transactioninfo.ethiotelecom.et/receipt/DL372T7U59"
    )
    assert extract_reference(message) == "DL372T7U59"
    assert extract_reference(message, prefer_cbe_bank=True) == "FT26337NMLD8"


def test_extract_reference_does_not_invent_one():
    assert extract_reference("hello there, I paid") is None
    assert extract_reference("Refunded ETB 5.00 to you") is None   # 'Ref' inside another word
    assert extract_reference("12345") is None                      # too short to be an id
    assert extract_reference("5.00") is None
    assert extract_reference("") is None and extract_reference(None) is None
