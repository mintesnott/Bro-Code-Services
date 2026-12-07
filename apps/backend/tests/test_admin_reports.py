import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select, update

from app.models import (
    BankTransaction,
    BankTransactionStatus,
    Customer,
    Device,
    Order,
    OrderAssignment,
    OrderStatus,
    Payment,
    PaymentMethod,
    PaymentStatus,
    ReceivingAccount,
    VerificationMethod,
    WalletAccount,
    WalletDeposit,
    WalletDepositStatus,
    WalletTransaction,
    WalletTransactionType,
)
from app.models.rewards import (
    CampaignType,
    Referral,
    ReferralStatus,
    RewardCampaign,
    RewardClaim,
    RewardClaimStatus,
    RewardTransaction,
    RewardTransactionType,
    RewardType,
)
from tests.helpers import API, place_order, register_customer


async def test_report_counts_only_customers_with_orders_in_selected_period(
    client, bot_h, catalog, db, super_h
):
    # Customer 1001 has two orders in the period.
    # Customer 2002 has one order in the period.
    # Customer 3003 has an order outside the period.
    for telegram_id in (1001, 2002, 3003):
        await register_customer(client, bot_h, telegram_id)

    first_order = await place_order(
        client, bot_h, catalog.p5.id, telegram_id=1001
    )
    second_order = await place_order(
        client, bot_h, catalog.p10.id, telegram_id=1001
    )
    third_order = await place_order(
        client, bot_h, catalog.p5.id, telegram_id=2002
    )
    outside_order = await place_order(
        client, bot_h, catalog.p5.id, telegram_id=3003
    )

    inside_period = datetime(2026, 1, 15, 12, 0, tzinfo=UTC)
    outside_period = datetime(2026, 1, 5, 12, 0, tzinfo=UTC)

    for order in (first_order, second_order, third_order):
        await db.execute(
            update(Order)
            .where(Order.order_number == order["order_number"])
            .values(created_at=inside_period)
        )

    await db.execute(
        update(Order)
        .where(Order.order_number == outside_order["order_number"])
        .values(created_at=outside_period)
    )

    # New customers is a separate metric based on customer creation dates.
    await db.execute(
        update(Customer)
        .where(Customer.telegram_id == 1001)
        .values(created_at=inside_period)
    )
    await db.execute(
        update(Customer)
        .where(Customer.telegram_id == 2002)
        .values(created_at=outside_period)
    )
    await db.execute(
        update(Customer)
        .where(Customer.telegram_id == 3003)
        .values(created_at=inside_period)
    )
    await db.commit()

    response = await client.get(
        f"{API}/admin/reports",
        params={
            "period": "custom",
            "start_date": "2026-01-10",
            "end_date": "2026-01-20",
        },
        headers=super_h,
    )

    assert response.status_code == 200, response.text
    summary = response.json()["summary"]

    assert summary["orders"] == 3
    assert summary["total_customers"] == 2
    assert summary["new_customers"] == 2


async def test_report_includes_wallet_liability_and_verified_deposits(
    client, bot_h, db, super_h
):
    for telegram_id in (4001, 4002):
        await register_customer(client, bot_h, telegram_id)

    customers = (
        await db.execute(
            select(Customer).where(Customer.telegram_id.in_([4001, 4002]))
        )
    ).scalars().all()
    by_telegram_id = {customer.telegram_id: customer for customer in customers}

    db.add_all([
        WalletAccount(
            customer_id=by_telegram_id[4001].id,
            currency="ETB",
            balance=Decimal("120.50"),
        ),
        WalletAccount(
            customer_id=by_telegram_id[4001].id,
            currency="USD",
            balance=Decimal("5.00"),
        ),
        WalletAccount(
            customer_id=by_telegram_id[4002].id,
            currency="ETB",
            balance=Decimal("0.00"),
        ),
        WalletDeposit(
            customer_id=by_telegram_id[4001].id,
            amount=Decimal("50.00"),
            currency="ETB",
            method=PaymentMethod.TELEBIRR,
            status=WalletDepositStatus.VERIFIED,
            verified_at=datetime(2026, 1, 15, 12, tzinfo=UTC),
        ),
        WalletDeposit(
            customer_id=by_telegram_id[4002].id,
            amount=Decimal("25.00"),
            currency="ETB",
            method=PaymentMethod.BANK_TRANSFER,
            status=WalletDepositStatus.PENDING,
            verified_at=datetime(2026, 1, 15, 12, tzinfo=UTC),
        ),
    ])
    await db.commit()

    response = await client.get(
        f"{API}/admin/reports",
        params={
            "period": "custom",
            "start_date": "2026-01-10",
            "end_date": "2026-01-20",
        },
        headers=super_h,
    )

    assert response.status_code == 200, response.text
    wallet = response.json()["financial"]["wallet"]

    assert wallet["total_wallet_customers"] == 2
    assert wallet["customers_with_positive_balance"] == 1
    assert {
        item["currency"]: item["total_balance"]
        for item in wallet["liability_by_currency"]
    } == {"ETB": "120.50", "USD": "5.00"}
    assert wallet["verified_deposits"]["count"] == 1
    assert wallet["verified_deposits"]["totals_by_currency"] == [
        {"currency": "ETB", "count": 1, "amount": "50.00"}
    ]
    assert wallet["verified_deposits"]["payment_methods"] == [
        {
            "method": "telebirr",
            "currency": "ETB",
            "count": 1,
            "amount": "50.00",
        }
    ]


async def test_wallet_balances_search_pagination_and_permissions(
    client, bot_h, db, super_h, support_h
):
    for telegram_id in (5001, 5002):
        await register_customer(client, bot_h, telegram_id)

    customers = (
        await db.execute(
            select(Customer).where(Customer.telegram_id.in_([5001, 5002]))
        )
    ).scalars().all()
    by_telegram_id = {customer.telegram_id: customer for customer in customers}

    db.add_all([
        WalletAccount(
            customer_id=by_telegram_id[5001].id,
            currency="ETB",
            balance=Decimal("80.00"),
        ),
        WalletAccount(
            customer_id=by_telegram_id[5001].id,
            currency="USD",
            balance=Decimal("3.00"),
        ),
        WalletAccount(
            customer_id=by_telegram_id[5002].id,
            currency="ETB",
            balance=Decimal("0.00"),
        ),
    ])
    await db.commit()

    response = await client.get(
        f"{API}/admin/reports/wallet-balances",
        params={"search": "5001", "limit": 1, "offset": 0},
        headers=super_h,
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["total"] == 2
    assert payload["limit"] == 1
    assert payload["offset"] == 0
    assert len(payload["items"]) == 1
    assert payload["items"][0]["telegram_id"] == 5001

    currency_response = await client.get(
        f"{API}/admin/reports/wallet-balances",
        params={"currency": "usd"},
        headers=super_h,
    )
    assert currency_response.status_code == 200, currency_response.text
    currency_payload = currency_response.json()
    assert currency_payload["total"] == 1
    assert currency_payload["items"][0]["currency"] == "USD"
    assert currency_payload["items"][0]["balance"] == "3.00"

    forbidden = await client.get(
        f"{API}/admin/reports/wallet-balances",
        headers=support_h,
    )
    assert forbidden.status_code == 403


async def test_receiving_account_reconciliation_counts_both_funding_paths_by_currency(
    client, bot_h, catalog, db, super_h
):
    telegram_id = 6001
    await register_customer(client, bot_h, telegram_id)

    order_data = await place_order(
        client, bot_h, catalog.p5.id, telegram_id=telegram_id
    )
    order = await db.scalar(
        select(Order).where(Order.order_number == order_data["order_number"])
    )
    customer = await db.scalar(
        select(Customer).where(Customer.telegram_id == telegram_id)
    )

    received_at = datetime(2026, 1, 15, 12, tzinfo=UTC)
    account = ReceivingAccount(
        method=PaymentMethod.BANK_TRANSFER,
        label="Reconciliation Test Account",
        account_name="Test Account",
        account_number="100000000001",
        is_active=True,
    )
    db.add(account)
    await db.flush()

    device = Device(
        name="Reconciliation Test Device",
        key_hash="reconciliation-test-device-key",
        receiving_account_id=account.id,
        is_active=True,
    )
    db.add(device)
    await db.flush()

    payment = Payment(
        order_id=order.id,
        method=PaymentMethod.BANK_TRANSFER,
        status=PaymentStatus.VERIFIED,
        amount=order.total_amount,
        currency="ETB",
        receiving_account_id=account.id,
        verification_method=VerificationMethod.MANUAL,
        verified_at=received_at,
    )
    deposit = WalletDeposit(
        customer_id=customer.id,
        amount=Decimal("17.25"),
        currency="USD",
        method=PaymentMethod.BANK_TRANSFER,
        status=WalletDepositStatus.VERIFIED,
        receiving_account_id=account.id,
        verification_method=VerificationMethod.MANUAL,
        verified_at=received_at,
    )
    db.add_all([payment, deposit])
    await db.flush()

    order_transaction = BankTransaction(
        device_id=device.id,
        receiving_account_id=account.id,
        method=PaymentMethod.BANK_TRANSFER,
        reference="RECON-ORDER-6001",
        amount=order.total_amount,
        currency="ETB",
        received_at=received_at,
        occurred_at=received_at,
        raw_message="Matched order payment test evidence",
        status=BankTransactionStatus.MATCHED,
        payment_id=payment.id,
        matched_at=received_at,
    )
    deposit_transaction = BankTransaction(
        device_id=device.id,
        receiving_account_id=account.id,
        method=PaymentMethod.BANK_TRANSFER,
        reference="RECON-DEPOSIT-6001",
        amount=Decimal("17.25"),
        currency="USD",
        received_at=received_at,
        occurred_at=received_at,
        raw_message="Matched wallet deposit test evidence",
        status=BankTransactionStatus.MATCHED,
        wallet_deposit_id=deposit.id,
        matched_at=received_at,
    )
    unmatched_transaction = BankTransaction(
        device_id=device.id,
        receiving_account_id=account.id,
        method=PaymentMethod.BANK_TRANSFER,
        reference="RECON-UNMATCHED-6001",
        amount=Decimal("99.00"),
        currency="ETB",
        received_at=received_at,
        occurred_at=received_at,
        raw_message="Unmatched test evidence",
        status=BankTransactionStatus.UNMATCHED,
    )
    db.add_all([
        order_transaction,
        deposit_transaction,
        unmatched_transaction,
    ])
    await db.commit()

    response = await client.get(
        f"{API}/admin/reports",
        params={
            "period": "custom",
            "start_date": "2026-01-10",
            "end_date": "2026-01-20",
        },
        headers=super_h,
    )

    assert response.status_code == 200, response.text
    accounts = response.json()["financial"]["receiving_accounts"]
    result = next(
        item for item in accounts if item["account_id"] == str(account.id)
    )

    assert result["matched_transaction_count"] == 2
    assert result["funding_breakdown"]["order_payments"]
    assert result["funding_breakdown"]["wallet_deposits"]
    assert {
        item["currency"] for item in result["totals_by_currency"]
    } == {"ETB", "USD"}

async def test_wallet_transactions_filters_pagination_dates_and_permissions(
    client, bot_h, db, super_h, support_h
):
    await register_customer(client, bot_h, 7001)
    customer = await db.scalar(
        select(Customer).where(Customer.telegram_id == 7001)
    )
    account = WalletAccount(
        customer_id=customer.id,
        currency="ETB",
        balance=Decimal("75.00"),
    )
    db.add(account)
    await db.flush()

    db.add_all([
        WalletTransaction(
            wallet_account_id=account.id,
            transaction_type=WalletTransactionType.CREDIT,
            amount=Decimal("50.00"),
            balance_after=Decimal("50.00"),
            currency="ETB",
            source_type="deposit",
            idempotency_key="report-wallet-credit-7001",
            note="Wallet deposit",
            created_at=datetime(2026, 1, 15, 20, 59, tzinfo=UTC),
        ),
        WalletTransaction(
            wallet_account_id=account.id,
            transaction_type=WalletTransactionType.DEBIT,
            amount=Decimal("10.00"),
            balance_after=Decimal("40.00"),
            currency="ETB",
            source_type="order",
            idempotency_key="report-wallet-debit-7001",
            note="Order checkout",
            created_at=datetime(2026, 1, 15, 21, 0, tzinfo=UTC),
        ),
        WalletTransaction(
            wallet_account_id=account.id,
            transaction_type=WalletTransactionType.REFUND,
            amount=Decimal("25.00"),
            balance_after=Decimal("75.00"),
            currency="ETB",
            source_type="deposit",
            idempotency_key="report-wallet-refund-7001",
            note="Refund",
            created_at=datetime(2026, 1, 14, 20, 59, tzinfo=UTC),
        ),
    ])
    await db.commit()

    filtered = await client.get(
        f"{API}/admin/reports/wallet-transactions",
        params={
            "search": "7001",
            "transaction_type": "credit",
            "source_type": "deposit",
            "currency": "etb",
            "start_date": "2026-01-15",
            "end_date": "2026-01-15",
        },
        headers=super_h,
    )
    assert filtered.status_code == 200, filtered.text
    payload = filtered.json()
    assert payload["total"] == 1
    assert len(payload["items"]) == 1
    item = payload["items"][0]
    assert item["customer_name"] == customer.full_name
    assert item["telegram_id"] == 7001
    assert item["transaction_type"] == "credit"
    assert item["amount"] == "50.00"
    assert item["balance_after"] == "50.00"
    assert item["currency"] == "ETB"
    assert item["source_type"] == "deposit"
    assert item["note"] == "Wallet deposit"
    assert item["created_by_name"] is None

    paginated = await client.get(
        f"{API}/admin/reports/wallet-transactions",
        params={"search": "7001", "limit": 1, "offset": 1},
        headers=super_h,
    )
    assert paginated.status_code == 200, paginated.text
    page = paginated.json()
    assert page["total"] == 3
    assert page["limit"] == 1
    assert page["offset"] == 1
    assert len(page["items"]) == 1

    forbidden = await client.get(
        f"{API}/admin/reports/wallet-transactions",
        headers=support_h,
    )
    assert forbidden.status_code == 403

    incomplete_dates = await client.get(
        f"{API}/admin/reports/wallet-transactions",
        params={"start_date": "2026-01-15"},
        headers=super_h,
    )
    assert incomplete_dates.status_code == 400

    reversed_dates = await client.get(
        f"{API}/admin/reports/wallet-transactions",
        params={
            "start_date": "2026-01-16",
            "end_date": "2026-01-15",
        },
        headers=super_h,
    )
    assert reversed_dates.status_code == 400

async def test_campaign_reports_include_activity_and_progress_snapshots(
    client, bot_h, db, super_h, support_h
):
    period_start = datetime(2026, 1, 15, 12, 0, tzinfo=UTC)
    campaign_start = datetime(2026, 1, 1, tzinfo=UTC)
    campaign_end = datetime(2026, 2, 1, tzinfo=UTC)

    telegram_ids = (8101, 8102, 8103, 8104, 8105, 8106)
    for telegram_id in telegram_ids:
        await register_customer(client, bot_h, telegram_id)

    customers = {}
    for telegram_id in telegram_ids:
        customers[telegram_id] = await db.scalar(
            select(Customer).where(Customer.telegram_id == telegram_id)
        )

    def make_campaign(name, campaign_type, **kwargs):
        return RewardCampaign(
            name=name,
            description=f"{name} description",
            campaign_type=campaign_type,
            reward_type=RewardType.STORE_CREDIT,
            reward_value=Decimal("20.00"),
            reward_cost=Decimal("10.00"),
            currency="ETB",
            minimum_paid_orders=kwargs.get("minimum_paid_orders", 0),
            referrals_required=kwargs.get("referrals_required", 1),
            max_winners=kwargs.get("max_winners"),
            budget_limit=Decimal("100.00"),
            reserved_budget=Decimal("10.00"),
            spent_budget=Decimal("5.00"),
            starts_at=campaign_start,
            ends_at=campaign_end,
            is_active=True,
        )

    discount = make_campaign("January discount", CampaignType.DISCOUNT)
    referral_campaign = make_campaign(
        "January referrals",
        CampaignType.REFERRAL,
        max_winners=5,
    )
    milestone = make_campaign(
        "January milestone",
        CampaignType.MILESTONE,
        minimum_paid_orders=2,
        max_winners=5,
    )
    lucky_draw = make_campaign(
        "January lucky draw",
        CampaignType.LUCKY_DRAW,
        max_winners=1,
    )
    db.add_all([discount, referral_campaign, milestone, lucky_draw])
    await db.flush()

    db.add_all([
        Referral(
            campaign_id=referral_campaign.id,
            referrer_customer_id=customers[8101].id,
            referred_customer_id=customers[8102].id,
            status=ReferralStatus.PENDING,
        ),
        Referral(
            campaign_id=referral_campaign.id,
            referrer_customer_id=customers[8101].id,
            referred_customer_id=customers[8103].id,
            status=ReferralStatus.QUALIFIED,
            qualified_at=period_start,
        ),
    ])

    async def add_completed_order(customer, completed_at):
        db.add(
            Order(
                order_number=uuid.uuid4().hex[:20],
                customer_id=customer.id,
                status=OrderStatus.COMPLETED,
                completed_at=completed_at,
                subtotal_amount=Decimal("20.00"),
                discount_amount=Decimal("0.00"),
                total_amount=Decimal("20.00"),
                expires_at=completed_at + timedelta(days=1),
                currency="ETB",
            )
        )

    # Customer 8104 reached the threshold but has a cancelled claim.
    await add_completed_order(customers[8104], period_start)
    await add_completed_order(
        customers[8104], period_start + timedelta(hours=1)
    )
    db.add(
        RewardClaim(
            campaign_id=milestone.id,
            customer_id=customers[8104].id,
            status=RewardClaimStatus.CANCELLED,
            claimed_at=period_start,
            created_at=period_start,
        )
    )

    # Customer 8105 is still progressing toward the threshold.
    await add_completed_order(customers[8105], period_start)

    # Customer 8106 reached the threshold and is awaiting allocation.
    await add_completed_order(customers[8106], period_start)
    await add_completed_order(
        customers[8106], period_start + timedelta(hours=2)
    )

    db.add_all([
        RewardClaim(
            campaign_id=referral_campaign.id,
            customer_id=customers[8101].id,
            status=RewardClaimStatus.RESERVED,
            claimed_at=period_start,
            created_at=period_start,
        ),
        RewardClaim(
            campaign_id=referral_campaign.id,
            customer_id=customers[8102].id,
            status=RewardClaimStatus.REJECTED,
            claimed_at=period_start - timedelta(days=1),
            created_at=period_start - timedelta(days=1),
        ),
    ])

    for transaction_type, amount in (
        (RewardTransactionType.RESERVE, "10.00"),
        (RewardTransactionType.RELEASE, "10.00"),
        (RewardTransactionType.SPEND, "7.00"),
        (RewardTransactionType.ADJUSTMENT, "2.00"),
    ):
        db.add(
            RewardTransaction(
                campaign_id=milestone.id,
                customer_id=customers[8104].id,
                transaction_type=transaction_type,
                amount=Decimal(amount),
                currency="ETB",
                idempotency_key=f"campaign-report-{transaction_type.value}",
                created_at=period_start,
            )
        )

    db.add(
        RewardTransaction(
            campaign_id=milestone.id,
            customer_id=customers[8104].id,
            transaction_type=RewardTransactionType.ADJUSTMENT,
            amount=Decimal("99.00"),
            currency="ETB",
            idempotency_key="campaign-report-outside-period",
            created_at=period_start - timedelta(days=1),
        )
    )
    await db.commit()

    response = await client.get(
        f"{API}/admin/reports/campaigns",
        params={
            "start_date": "2026-01-15",
            "end_date": "2026-01-15",
        },
        headers=super_h,
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["total"] == 3

    items = {item["name"]: item for item in data["items"]}
    assert "January lucky draw" not in items

    referral_item = items["January referrals"]
    assert referral_item["claim_activity"] == {"reserved": 1}
    assert referral_item["referral_progress_snapshot"] == {
        "referrals_required": 1,
        "total_referrals": 2,
        "status_counts": {"pending": 1, "qualified": 1},
        "qualified_or_rewarded": 1,
    }

    milestone_item = items["January milestone"]
    progress = milestone_item["milestone_progress_snapshot"]
    assert progress["customers_tracked"] == 3
    assert progress["allocation_statuses"] == {
        "claim_exists": 1,
        "in_progress": 1,
        "awaiting_allocation": 1,
    }

    transactions = {
        item["transaction_type"]: item
        for item in milestone_item["reward_transaction_activity"]
    }
    assert set(transactions) == {"reserve", "release", "spend", "adjustment"}
    assert transactions["reserve"]["gross_amount"] == "10.00"
    assert transactions["release"]["gross_amount"] == "10.00"
    assert transactions["spend"]["gross_amount"] == "7.00"
    assert transactions["adjustment"]["gross_amount"] == "2.00"
    assert all(item["count"] == 1 for item in transactions.values())

    assert milestone_item["budget_snapshot"] == {
        "budget_limit": "100.00",
        "reserved_budget": "10.00",
        "spent_budget": "5.00",
        "remaining_budget": "85.00",
    }

    filtered = await client.get(
        f"{API}/admin/reports/campaigns",
        params={"campaign_type": "milestone", "currency": "etb"},
        headers=super_h,
    )
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 1
    assert filtered.json()["items"][0]["name"] == "January milestone"

    paginated = await client.get(
        f"{API}/admin/reports/campaigns",
        params={"limit": 1, "offset": 1},
        headers=super_h,
    )
    assert paginated.status_code == 200
    assert paginated.json()["total"] == 3
    assert len(paginated.json()["items"]) == 1
    assert paginated.json()["offset"] == 1

    denied = await client.get(
        f"{API}/admin/reports/campaigns",
        headers=support_h,
    )
    assert denied.status_code == 403

    incomplete_dates = await client.get(
        f"{API}/admin/reports/campaigns",
        params={"start_date": "2026-01-15"},
        headers=super_h,
    )
    assert incomplete_dates.status_code == 400

    reversed_dates = await client.get(
        f"{API}/admin/reports/campaigns",
        params={
            "start_date": "2026-01-16",
            "end_date": "2026-01-15",
        },
        headers=super_h,
    )
    assert reversed_dates.status_code == 400


async def test_main_report_respects_admin_scope_and_support_financial_permissions(
    client, bot_h, catalog, db, make_admin, support_h
):
    for telegram_id in (9101, 9102):
        await register_customer(client, bot_h, telegram_id)

    first = await place_order(
        client, bot_h, catalog.p5.id, telegram_id=9101
    )
    second = await place_order(
        client, bot_h, catalog.p5.id, telegram_id=9102
    )

    orders = (
        await db.execute(
            select(Order).where(
                Order.order_number.in_([
                    first["order_number"],
                    second["order_number"],
                ])
            )
        )
    ).scalars().all()
    by_number = {order.order_number: order for order in orders}

    assigned_admin_telegram_id = 987654321
    db.add(
        OrderAssignment(
            order_id=by_number[first["order_number"]].id,
            assigned_admin_telegram_id=assigned_admin_telegram_id,
        )
    )

    report_date = datetime(2026, 1, 15, 12, tzinfo=UTC)
    await db.execute(
        update(Order)
        .where(Order.id.in_([order.id for order in orders]))
        .values(created_at=report_date)
    )
    await db.commit()

    admin_headers = await make_admin(
        "admin",
        telegram_id=assigned_admin_telegram_id,
    )
    admin_without_telegram_headers = await make_admin("admin")

    params = {
        "period": "custom",
        "start_date": "2026-01-10",
        "end_date": "2026-01-20",
    }

    assigned_admin_response = await client.get(
        f"{API}/admin/reports",
        params=params,
        headers=admin_headers,
    )
    assert assigned_admin_response.status_code == 200
    assert assigned_admin_response.json()["summary"]["orders"] == 1
    assert assigned_admin_response.json()["financial"] is not None

    unassigned_admin_response = await client.get(
        f"{API}/admin/reports",
        params=params,
        headers=admin_without_telegram_headers,
    )
    assert unassigned_admin_response.status_code == 200
    assert unassigned_admin_response.json()["summary"]["orders"] == 0
    assert unassigned_admin_response.json()["financial"] is not None

    support_response = await client.get(
        f"{API}/admin/reports",
        params=params,
        headers=support_h,
    )
    assert support_response.status_code == 200
    assert support_response.json()["summary"]["orders"] == 2
    assert support_response.json()["financial"] is None
