from decimal import Decimal

from sqlalchemy import select

from app.models import WalletAccount, WalletDeposit
from tests.helpers import API, register_customer


async def test_wallet_balance_is_zero_without_creating_account(client, bot_h, db):
    await register_customer(client, bot_h)

    response = await client.get(
        f"{API}/bot/wallet",
        params={"telegram_id": 1001},
        headers=bot_h,
    )

    assert response.status_code == 200, response.text
    assert response.json() == {"balance": "0.00", "currency": "ETB"}

    account = await db.scalar(
        select(WalletAccount).where(WalletAccount.customer_id.is_not(None))
    )
    assert account is None


async def test_customer_can_create_telebirr_wallet_deposit(client, bot_h):
    await register_customer(client, bot_h)

    response = await client.post(
        f"{API}/bot/wallet/deposits",
        headers=bot_h,
        json={
            "telegram_id": 1001,
            "amount": "50.00",
            "method": "telebirr",
            "reference": "WALLET-API-001",
        },
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["amount"] == "50.00"
    assert body["method"] == "telebirr"
    assert body["status"] == "pending"
    assert body["claimed_reference"] == "WALLET-API-001"
    assert not {"admin_note", "reviewed_by", "created_by"} & body.keys()


async def test_customer_can_create_bank_transfer_wallet_deposit(client, bot_h):
    await register_customer(client, bot_h)

    response = await client.post(
        f"{API}/bot/wallet/deposits",
        headers=bot_h,
        json={
            "telegram_id": 1001,
            "amount": "75.00",
            "method": "bank_transfer",
        },
    )

    assert response.status_code == 201, response.text
    assert response.json()["method"] == "bank_transfer"
    assert response.json()["status"] == "pending"


async def test_wallet_deposit_history_is_customer_scoped(client, bot_h):
    await register_customer(client, bot_h)
    await register_customer(client, bot_h, 2002)

    for telegram_id, reference in (
        (1001, "WALLET-OWN-001"),
        (2002, "WALLET-OTHER-001"),
    ):
        response = await client.post(
            f"{API}/bot/wallet/deposits",
            headers=bot_h,
            json={
                "telegram_id": telegram_id,
                "amount": "25.00",
                "method": "telebirr",
                "reference": reference,
            },
        )
        assert response.status_code == 201, response.text

    response = await client.get(
        f"{API}/bot/wallet/deposits",
        params={"telegram_id": 1001},
        headers=bot_h,
    )

    assert response.status_code == 200, response.text
    assert len(response.json()) == 1
    assert response.json()[0]["claimed_reference"] == "WALLET-OWN-001"


async def test_empty_wallet_has_no_transaction_history(client, bot_h):
    await register_customer(client, bot_h)

    response = await client.get(
        f"{API}/bot/wallet/transactions",
        params={"telegram_id": 1001},
        headers=bot_h,
    )

    assert response.status_code == 200, response.text
    assert response.json() == []


async def test_wallet_rejects_cbe_birr_deposit_method(client, bot_h):
    await register_customer(client, bot_h)

    response = await client.post(
        f"{API}/bot/wallet/deposits",
        headers=bot_h,
        json={
            "telegram_id": 1001,
            "amount": "50.00",
            "method": "cbe_birr",
        },
    )

    assert response.status_code == 422



async def test_wallet_endpoints_require_registered_customer(client, bot_h):
    await register_customer(client, bot_h)

    for endpoint in ("wallet", "wallet/deposits", "wallet/transactions"):
        response = await client.get(
            f"{API}/bot/{endpoint}",
            params={"telegram_id": 999},
            headers=bot_h,
        )
        assert response.status_code == 404, response.text


async def test_wallet_endpoints_require_bot_authentication(client, bot_h):
    await register_customer(client, bot_h)

    response = await client.get(
        f"{API}/bot/wallet",
        params={"telegram_id": 1001},
    )
    assert response.status_code == 401


async def test_wallet_rejects_invalid_deposit_amounts(client, bot_h):
    await register_customer(client, bot_h)

    for amount in ("0", "-5.00", "10.001"):
        response = await client.post(
            f"{API}/bot/wallet/deposits",
            headers=bot_h,
            json={
                "telegram_id": 1001,
                "amount": amount,
                "method": "telebirr",
                "reference": "WALLET-INVALID-AMOUNT",
            },
        )
        assert response.status_code == 422, (amount, response.text)


async def test_telebirr_deposit_without_reference_remains_pending(client, bot_h):
    await register_customer(client, bot_h)

    response = await client.post(
        f"{API}/bot/wallet/deposits",
        headers=bot_h,
        json={
            "telegram_id": 1001,
            "amount": "30.00",
            "method": "telebirr",
        },
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "pending"
    assert body["claimed_reference"] is None
    assert not {"admin_note", "reviewed_by", "created_by"} & body.keys()
