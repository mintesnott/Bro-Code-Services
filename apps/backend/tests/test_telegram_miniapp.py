import hashlib
import hmac
import json
import time
import uuid
from urllib.parse import urlencode

import pytest

from app.core.config import settings
from app.core.security import create_access_token
from app.models import Customer
from app.services.telegram_webapp import validate_telegram_webapp_init_data
from tests.helpers import API

BOT_TOKEN = "test-miniapp-bot-token"


def signed_init_data(user=None, *, auth_date=None, start_param=None):
    fields = {
        "auth_date": str(auth_date if auth_date is not None else int(time.time())),
        "query_id": "test-query-id",
        "user": json.dumps(
            user or {"id": 71001, "first_name": "Mini", "last_name": "Customer"},
            separators=(",", ":"),
        ),
    }
    if start_param is not None:
        fields["start_param"] = start_param

    data_check_string = "\n".join(
        f"{key}={value}" for key, value in sorted(fields.items())
    )
    secret_key = hmac.new(
        b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256
    ).digest()
    fields["hash"] = hmac.new(
        secret_key, data_check_string.encode(), hashlib.sha256
    ).hexdigest()
    return urlencode(fields)


def test_valid_telegram_init_data_returns_verified_identity():
    init_data = signed_init_data(start_param="REF123")

    identity = validate_telegram_webapp_init_data(init_data, BOT_TOKEN)

    assert identity["telegram_id"] == 71001
    assert identity["full_name"] == "Mini Customer"
    assert identity["referral_code"] == "REF123"


def test_tampered_telegram_init_data_is_rejected():
    init_data = signed_init_data().replace("Mini", "Other")

    with pytest.raises(ValueError):
        validate_telegram_webapp_init_data(init_data, BOT_TOKEN)


@pytest.mark.parametrize("offset_seconds", [-3600, 120])
def test_stale_or_future_telegram_init_data_is_rejected(offset_seconds):
    auth_date = int(time.time()) + offset_seconds
    with pytest.raises(ValueError):
        validate_telegram_webapp_init_data(
            signed_init_data(auth_date=auth_date),
            BOT_TOKEN,
            max_age_seconds=900,
        )


def test_duplicate_init_data_fields_are_rejected():
    init_data = signed_init_data() + "&auth_date=1"

    with pytest.raises(ValueError):
        validate_telegram_webapp_init_data(init_data, BOT_TOKEN)


def test_invalid_telegram_user_type_is_rejected():
    init_data = signed_init_data(user=["not", "an", "object"])

    with pytest.raises(TypeError):
        validate_telegram_webapp_init_data(init_data, BOT_TOKEN)


async def test_auth_fails_closed_when_bot_token_is_not_configured(
    client, monkeypatch
):
    monkeypatch.setattr(settings, "TELEGRAM_BOT_TOKEN", "")

    response = await client.post(
        f"{API}/miniapp/auth",
        json={"init_data": signed_init_data()},
    )

    assert response.status_code == 503


async def test_auth_rejects_malformed_user_data_with_401(client, monkeypatch):
    monkeypatch.setattr(settings, "TELEGRAM_BOT_TOKEN", BOT_TOKEN)

    response = await client.post(
        f"{API}/miniapp/auth",
        json={"init_data": signed_init_data(user=["invalid"])},
    )

    assert response.status_code == 401


async def test_valid_auth_creates_customer_and_isolates_token_types(
    client, monkeypatch
):
    monkeypatch.setattr(settings, "TELEGRAM_BOT_TOKEN", BOT_TOKEN)

    response = await client.post(
        f"{API}/miniapp/auth",
        json={"init_data": signed_init_data()},
    )

    assert response.status_code == 200, response.text
    result = response.json()
    assert result["customer"]["telegram_id"] == 71001
    assert result["token_type"] == "bearer"

    miniapp_headers = {
        "Authorization": f"Bearer {result['access_token']}"
    }
    me = await client.get(f"{API}/miniapp/me", headers=miniapp_headers)
    assert me.status_code == 200
    assert me.json()["id"] == result["customer"]["id"]

    # A Mini App token must not authenticate against admin endpoints.
    admin_me = await client.get(f"{API}/auth/me", headers=miniapp_headers)
    assert admin_me.status_code == 401

    # An admin token must not authenticate as a Mini App customer.
    admin_token = create_access_token(result["customer"]["id"])
    miniapp_me = await client.get(
        f"{API}/miniapp/me",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert miniapp_me.status_code == 401


async def test_blocked_customer_cannot_authenticate(client, db, monkeypatch):
    monkeypatch.setattr(settings, "TELEGRAM_BOT_TOKEN", BOT_TOKEN)

    db.add(
        Customer(
            telegram_id=71001,
            full_name="Blocked Customer",
            is_blocked=True,
        )
    )
    await db.commit()

    response = await client.post(
        f"{API}/miniapp/auth",
        json={"init_data": signed_init_data()},
    )

    assert response.status_code == 403


def test_miniapp_customer_schemas_do_not_expose_customer_ids_or_payer_details():
    from app.schemas.miniapp import (
        MiniAppOrderCreateIn,
        MiniAppPaymentClaimIn,
        MiniAppPhoneUpdateIn,
        MiniAppWalletDepositCreateIn,
        MiniAppWalletDepositOut,
    )

    assert "telegram_id" not in MiniAppOrderCreateIn.model_fields
    assert "telegram_id" not in MiniAppPaymentClaimIn.model_fields
    assert "telegram_id" not in MiniAppPhoneUpdateIn.model_fields
    assert "telegram_id" not in MiniAppWalletDepositCreateIn.model_fields

    for schema in (MiniAppPaymentClaimIn, MiniAppWalletDepositCreateIn):
        assert not {"payer_name", "payer_phone", "payer_account", "proof_url"} & set(
            schema.model_fields
        )

    assert not {
        "payer_name",
        "payer_phone",
        "proof_url",
    } & set(MiniAppWalletDepositOut.model_fields)


async def test_miniapp_customer_identity_cannot_be_overridden_by_request(
    client, db, monkeypatch
):
    from app.models import Customer

    monkeypatch.setattr(settings, "TELEGRAM_BOT_TOKEN", BOT_TOKEN)
    other = Customer(telegram_id=71002, full_name="Other Customer")
    db.add(other)
    await db.commit()

    auth_response = await client.post(
        f"{API}/miniapp/auth",
        json={"init_data": signed_init_data()},
    )
    assert auth_response.status_code == 200, auth_response.text
    headers = {
        "Authorization": f"Bearer {auth_response.json()['access_token']}"
    }

    profile_response = await client.get(
        f"{API}/miniapp/profile?telegram_id=71002",
        headers=headers,
    )
    assert profile_response.status_code == 200, profile_response.text
    assert profile_response.json()["full_name"] == "Mini Customer"

    address = "0x" + "a" * 40
    update_response = await client.put(
        f"{API}/miniapp/profile/crypto-addresses",
        headers=headers,
        json={"telegram_id": 71002, "bep20_address": address},
    )
    assert update_response.status_code == 200, update_response.text
    assert update_response.json()["bep20_address"] == address

    await db.refresh(other)
    assert other.bep20_address is None


async def test_customer_miniapp_routes_require_a_customer_session(client):
    for path in (
        "/miniapp/profile",
        "/miniapp/receiving-accounts",
        "/miniapp/campaigns",
        "/miniapp/lucky-draws",
        "/miniapp/referrals/campaigns",
        "/miniapp/cart",
        "/miniapp/orders",
        "/miniapp/wallet",
    ):
        response = await client.get(f"{API}{path}")
        assert response.status_code == 401, (path, response.text)


async def test_browser_preview_auth_is_disabled_unless_debug_and_opted_in(
    client, monkeypatch
):
    monkeypatch.setattr(settings, "DEBUG", True)
    monkeypatch.setattr(settings, "MINIAPP_DEV_AUTH_ENABLED", False)

    response = await client.post(f"{API}/miniapp/dev-auth")
    assert response.status_code == 404

    monkeypatch.setattr(settings, "MINIAPP_DEV_AUTH_ENABLED", True)
    monkeypatch.setattr(settings, "DEBUG", False)

    response = await client.post(f"{API}/miniapp/dev-auth")
    assert response.status_code == 404


async def test_browser_preview_auth_requires_a_configured_customer(
    client, monkeypatch
):
    monkeypatch.setattr(settings, "DEBUG", True)
    monkeypatch.setattr(settings, "MINIAPP_DEV_AUTH_ENABLED", True)
    monkeypatch.setattr(settings, "MINIAPP_DEV_AUTH_CUSTOMER_ID", None)

    response = await client.post(f"{API}/miniapp/dev-auth")
    assert response.status_code == 503


async def test_browser_preview_auth_rejects_unknown_customer(
    client, monkeypatch
):
    monkeypatch.setattr(settings, "DEBUG", True)
    monkeypatch.setattr(settings, "MINIAPP_DEV_AUTH_ENABLED", True)
    monkeypatch.setattr(settings, "MINIAPP_DEV_AUTH_CUSTOMER_ID", uuid.uuid4())

    response = await client.post(f"{API}/miniapp/dev-auth")
    assert response.status_code == 404


async def test_browser_preview_auth_rejects_blocked_or_unlinked_customers(
    client, db, monkeypatch
):
    monkeypatch.setattr(settings, "DEBUG", True)
    monkeypatch.setattr(settings, "MINIAPP_DEV_AUTH_ENABLED", True)

    blocked = Customer(
        telegram_id=71003,
        full_name="Blocked Preview Customer",
        is_blocked=True,
    )
    unlinked = Customer(full_name="Unlinked Preview Customer")
    db.add_all([blocked, unlinked])
    await db.commit()

    monkeypatch.setattr(settings, "MINIAPP_DEV_AUTH_CUSTOMER_ID", blocked.id)
    blocked_response = await client.post(f"{API}/miniapp/dev-auth")
    assert blocked_response.status_code == 403

    monkeypatch.setattr(settings, "MINIAPP_DEV_AUTH_CUSTOMER_ID", unlinked.id)
    unlinked_response = await client.post(f"{API}/miniapp/dev-auth")
    assert unlinked_response.status_code == 403


async def test_browser_preview_auth_uses_only_the_configured_customer(
    client, db, monkeypatch
):
    monkeypatch.setattr(settings, "DEBUG", True)
    monkeypatch.setattr(settings, "MINIAPP_DEV_AUTH_ENABLED", True)

    configured = Customer(
        telegram_id=71004,
        full_name="Configured Preview Customer",
    )
    attacker_selected = Customer(
        telegram_id=71005,
        full_name="Unselected Customer",
    )
    db.add_all([configured, attacker_selected])
    await db.commit()

    monkeypatch.setattr(settings, "MINIAPP_DEV_AUTH_CUSTOMER_ID", configured.id)
    response = await client.post(
        f"{API}/miniapp/dev-auth",
        json={"customer_id": str(attacker_selected.id)},
        headers={"Origin": "http://localhost:5174"},
    )

    assert response.status_code == 200, response.text
    result = response.json()
    assert result["customer"]["id"] == str(configured.id)
    assert result["customer"]["full_name"] == "Configured Preview Customer"

    headers = {"Authorization": f"Bearer {result['access_token']}"}
    me = await client.get(f"{API}/miniapp/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["id"] == str(configured.id)

    admin_me = await client.get(f"{API}/auth/me", headers=headers)
    assert admin_me.status_code == 401


async def test_browser_preview_auth_rejects_non_local_origins(
    client, db, monkeypatch
):
    monkeypatch.setattr(settings, "DEBUG", True)
    monkeypatch.setattr(settings, "MINIAPP_DEV_AUTH_ENABLED", True)
    customer = Customer(telegram_id=71006, full_name="Preview Customer")
    db.add(customer)
    await db.commit()
    monkeypatch.setattr(settings, "MINIAPP_DEV_AUTH_CUSTOMER_ID", customer.id)

    response = await client.post(
        f"{API}/miniapp/dev-auth",
        headers={"Origin": "https://example.com"},
    )
    assert response.status_code == 404
