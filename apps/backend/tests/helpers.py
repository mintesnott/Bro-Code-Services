from datetime import datetime, timedelta, timezone

API = "/api/v1"


def now_iso(minutes: int = 0) -> str:
    return (datetime.now(timezone.utc) + timedelta(minutes=minutes)).isoformat()


async def register_customer(client, bot_h, telegram_id: int = 1001):
    r = await client.put(
        f"{API}/bot/customers",
        json={"telegram_id": telegram_id, "full_name": f"Customer {telegram_id}"},
        headers=bot_h,
    )
    assert r.status_code == 200, r.text
    return r.json()


async def place_order(client, bot_h, product_id, telegram_id: int = 1001, quantity: int = 1):
    r = await client.post(
        f"{API}/bot/orders",
        json={
            "telegram_id": telegram_id,
            "items": [
                {
                    "product_id": str(product_id),
                    "quantity": quantity,
                    "customer_input": {"phone_number": "0911000000"},
                }
            ],
        },
        headers=bot_h,
    )
    assert r.status_code == 201, r.text
    return r.json()


async def get_order(client, bot_h, order_number: str, telegram_id: int = 1001):
    r = await client.get(
        f"{API}/bot/orders/{order_number}", params={"telegram_id": telegram_id}, headers=bot_h
    )
    assert r.status_code == 200, r.text
    return r.json()


async def claim(
    client,
    bot_h,
    order_number: str,
    reference: str | None = None,
    telegram_id: int = 1001,
    method: str = "telebirr",
    receiving_account_id=None,
    payer_name: str | None = None,
    payer_account: str | None = None,
):
    body = {"telegram_id": telegram_id, "method": method}
    if reference is not None:
        body["reference"] = reference
    if receiving_account_id:
        body["receiving_account_id"] = str(receiving_account_id)
    if payer_name is not None:
        body["payer_name"] = payer_name
    if payer_account is not None:
        body["payer_account"] = payer_account
    return await client.post(f"{API}/bot/orders/{order_number}/payment", json=body, headers=bot_h)


async def ingest(
    client,
    device_h,
    reference: str,
    amount: str = "5.00",
    method: str = "telebirr",
    currency: str = "ETB",
    received_at: str | None = None,
):
    return await client.post(
        f"{API}/device/transactions",
        json={
            "method": method,
            "reference": reference,
            "amount": amount,
            "currency": currency,
            "received_at": received_at or now_iso(),
            "raw_message": f"test sms {reference}",
        },
        headers=device_h,
    )


async def sms(client, device_h, body: str, sender: str = "CBE", received_at: str | None = None):
    """What the Android app does: forward the raw SMS text."""
    return await client.post(
        f"{API}/device/sms",
        json={"sender": sender, "body": body, "received_at": received_at or now_iso()},
        headers=device_h,
    )


async def pending_review(client, headers, status: str = "needs_review"):
    r = await client.get(f"{API}/admin/payments", params={"status": status}, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()
