import pytest

from bro_code_shared.phone_validation import (
    ethiopian_phone_network,
    phone_input_kind,
    valid_ethiopian_phone,
)


@pytest.mark.parametrize(
    "number",
    [
        "+251912345678",
        "251912345678",
        "0912345678",
        "+251712345678",
        "251712345678",
        "0712345678",
    ],
)
def test_general_phone_accepts_both_ethiopian_networks(number):
    assert valid_ethiopian_phone(number, "phone_number")


@pytest.mark.parametrize(
    "number",
    ["+251712345678", "251712345678", "0712345678"],
)
def test_safaricom_phone_accepts_safaricom_formats(number):
    assert valid_ethiopian_phone(number, "safaricom_phone_number")


@pytest.mark.parametrize(
    "number",
    ["+251912345678", "251912345678", "0912345678"],
)
def test_safaricom_phone_rejects_ethio_telecom_numbers(number):
    assert not valid_ethiopian_phone(number, "safaricom_phone_number")


@pytest.mark.parametrize(
    "number",
    ["+251912345678", "251912345678", "0912345678"],
)
def test_ethio_telecom_phone_accepts_ethio_formats(number):
    assert valid_ethiopian_phone(number, "ethio_telecom_phone_number")


@pytest.mark.parametrize(
    "number",
    ["+251712345678", "251712345678", "0712345678"],
)
def test_ethio_telecom_phone_rejects_safaricom_numbers(number):
    assert not valid_ethiopian_phone(number, "ethio_telecom_phone_number")


@pytest.mark.parametrize(
    "number",
    ["+251912345678", "251912345678", "0912345678", "071234567"],
)
def test_safaricom_phone_rejects_other_networks_and_invalid_lengths(number):
    assert not valid_ethiopian_phone(number, "safaricom_phone_number")


@pytest.mark.parametrize(
    "number",
    ["091234567", "09123456789", "0912 345678", "0912-345678", "0801234567"],
)
def test_general_phone_rejects_invalid_formats(number):
    assert not valid_ethiopian_phone(number, "phone_number")


@pytest.mark.parametrize(
    ("number", "network"),
    [
        ("+251912345678", "Ethio Telecom"),
        ("251912345678", "Ethio Telecom"),
        ("0912345678", "Ethio Telecom"),
        ("+251712345678", "Safaricom"),
        ("251712345678", "Safaricom"),
        ("0712345678", "Safaricom"),
    ],
)
def test_ethiopian_phone_network_detection(number, network):
    assert ethiopian_phone_network(number) == network


def test_ethiopian_phone_network_detection_rejects_unknown_prefix():
    assert ethiopian_phone_network("0812345678") is None


def test_phone_field_type_resolves_to_general_phone():
    assert phone_input_kind("recipient", "phone") == "phone_number"


def test_safaricom_field_type_resolves_to_safaricom_phone():
    assert phone_input_kind("recipient", "safaricom_phone_number") == "safaricom_phone_number"


def test_legacy_phone_number_key_is_still_recognized():
    assert phone_input_kind("phone_number", "text") == "phone_number"
