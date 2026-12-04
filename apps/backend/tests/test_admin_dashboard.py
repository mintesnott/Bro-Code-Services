from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.models import (
    Customer,
    PaymentMethod,
    WalletAccount,
    WalletDeposit,
    WalletDepositStatus,
)
from tests.helpers import API, register_customer


async def test_dashboard_includes_wallet_overview_for_super_admin(
    client, bot_h, db, super_h
):
    telegram_ids = (8101, 8102)
    for telegram_id in telegram_ids:
        await register_customer(client, bot_h, telegram_id)

    customers = (
        await db.execute(
            select(Customer).where(Customer.telegram_id.in_(telegram_ids))
        )
    ).scalars().all()
    by_telegram_id = {customer.telegram_id: customer for customer in customers}

    now = datetime.now(ZoneInfo("Africa/Addis_Ababa"))

    db.add_all([
        WalletAccount(
            customer_id=by_telegram_id[8101].id,
            currency="ETB",
            balance=Decimal("120.50"),
        ),
        WalletAccount(
            customer_id=by_telegram_id[8101].id,
            currency="USD",
            balance=Decimal("5.00"),
        ),
        WalletAccount(
            customer_id=by_telegram_id[8102].id,
            currency="ETB",
            balance=Decimal("0.00"),
        ),
        WalletDeposit(
            customer_id=by_telegram_id[8101].id,
            amount=Decimal("50.00"),
            currency="ETB",
            method=PaymentMethod.TELEBIRR,
            status=WalletDepositStatus.VERIFIED,
            verified_at=now,
        ),
        WalletDeposit(
            customer_id=by_telegram_id[8102].id,
            amount=Decimal("25.00"),
            currency="USD",
            method=PaymentMethod.BANK_TRANSFER,
            status=WalletDepositStatus.VERIFIED,
            verified_at=now,
        ),
        WalletDeposit(
            customer_id=by_telegram_id[8102].id,
            amount=Decimal("999.00"),
            currency="ETB",
            method=PaymentMethod.TELEBIRR,
            status=WalletDepositStatus.PENDING,
            verified_at=now,
        ),
    ])
    await db.commit()

    response = await client.get(
        f"{API}/admin/dashboard/summary",
        headers=super_h,
    )

    assert response.status_code == 200, response.text
    wallet = response.json()["payments"]["wallet"]

    assert wallet["total_wallet_customers"] == 2
    assert wallet["customers_with_positive_balance"] == 1
    assert {
        item["currency"]: item["total_balance"]
        for item in wallet["liability_by_currency"]
    } == {"ETB": "120.50", "USD": "5.00"}

    assert {
        (item["currency"], item["method"]): (
            item["count"],
            item["total_amount"],
        )
        for item in wallet["verified_deposits_today"]
    } == {
        ("ETB", "telebirr"): (1, "50.00"),
        ("USD", "bank_transfer"): (1, "25.00"),
    }


async def test_dashboard_hides_wallet_financial_overview_from_support(
    client, support_h
):
    response = await client.get(
        f"{API}/admin/dashboard/summary",
        headers=support_h,
    )

    assert response.status_code == 200, response.text
    assert response.json()["payments"] is None
