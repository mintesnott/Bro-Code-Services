from datetime import date, datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import String, cast, false, func, or_, select, tuple_

from app.api.deps import CurrentAdmin, DbSession, require_permission
from app.core.permissions import AdminRole, Permission, has_permission
from app.models import (
    AdminUser,
    BankTransaction,
    BankTransactionStatus,
    Customer,
    Order,
    OrderAssignment,
    OrderItem,
    OrderStatus,
    Payment,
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
)

router = APIRouter(
    prefix="/admin/reports",
    tags=["admin: reports"],
    dependencies=[Depends(require_permission(Permission.ORDERS_VIEW))],
)

REPORTING_TIMEZONE = ZoneInfo("Africa/Addis_Ababa")
SALES_STATUSES = (
    OrderStatus.PAID,
    OrderStatus.PROCESSING,
    OrderStatus.COMPLETED,
)


async def _wallet_financial_summary(
    db: DbSession,
    start_at: datetime,
    end_at: datetime,
) -> dict:
    """Return current wallet liability and verified deposits in the period."""
    total_wallet_customers = await db.scalar(
        select(func.count(func.distinct(WalletAccount.customer_id)))
    ) or 0
    customers_with_positive_balance = await db.scalar(
        select(func.count(func.distinct(WalletAccount.customer_id))).where(
            WalletAccount.balance > 0
        )
    ) or 0

    liability_rows = (
        await db.execute(
            select(
                WalletAccount.currency,
                func.sum(WalletAccount.balance),
                func.count(WalletAccount.id),
            )
            .group_by(WalletAccount.currency)
            .order_by(WalletAccount.currency)
        )
    ).all()

    deposit_filters = (
        WalletDeposit.status == WalletDepositStatus.VERIFIED,
        WalletDeposit.verified_at >= start_at,
        WalletDeposit.verified_at < end_at,
    )
    deposit_rows = (
        await db.execute(
            select(
                WalletDeposit.currency,
                func.count(WalletDeposit.id),
                func.sum(WalletDeposit.amount),
            )
            .where(*deposit_filters)
            .group_by(WalletDeposit.currency)
            .order_by(WalletDeposit.currency)
        )
    ).all()
    deposit_method_rows = (
        await db.execute(
            select(
                WalletDeposit.method,
                WalletDeposit.currency,
                func.count(WalletDeposit.id),
                func.sum(WalletDeposit.amount),
            )
            .where(*deposit_filters)
            .group_by(WalletDeposit.method, WalletDeposit.currency)
            .order_by(WalletDeposit.method, WalletDeposit.currency)
        )
    ).all()

    return {
        "total_wallet_customers": total_wallet_customers,
        "customers_with_positive_balance": customers_with_positive_balance,
        "liability_by_currency": [
            {
                "currency": currency,
                "total_balance": str(total or 0),
                "account_count": account_count,
            }
            for currency, total, account_count in liability_rows
        ],
        "verified_deposits": {
            "count": sum(count for _, count, _ in deposit_rows),
            "totals_by_currency": [
                {
                    "currency": currency,
                    "count": count,
                    "amount": str(amount or 0),
                }
                for currency, count, amount in deposit_rows
            ],
            "payment_methods": [
                {
                    "method": method.value,
                    "currency": currency,
                    "count": count,
                    "amount": str(amount or 0),
                }
                for method, currency, count, amount in deposit_method_rows
            ],
        },
    }


async def _receiving_account_reconciliation(
    db: DbSession,
    start_at: datetime,
    end_at: datetime,
    scoped_order,
) -> list[dict]:
    """Count each matched bank transaction once, split by funding target."""
    transaction_time = func.coalesce(
        BankTransaction.occurred_at,
        BankTransaction.received_at,
    )
    common_filters = (
        BankTransaction.status == BankTransactionStatus.MATCHED,
        transaction_time >= start_at,
        transaction_time < end_at,
        BankTransaction.receiving_account_id.is_not(None),
    )

    order_rows = (
        await db.execute(
            select(
                BankTransaction.receiving_account_id,
                BankTransaction.currency,
                func.count(func.distinct(BankTransaction.id)),
                func.sum(BankTransaction.amount),
            )
            .join(Payment, Payment.id == BankTransaction.payment_id)
            .join(Order, Order.id == Payment.order_id)
            .where(
                *common_filters,
                Payment.status == PaymentStatus.VERIFIED,
                scoped_order,
            )
            .group_by(
                BankTransaction.receiving_account_id,
                BankTransaction.currency,
            )
        )
    ).all()

    deposit_rows = (
        await db.execute(
            select(
                BankTransaction.receiving_account_id,
                BankTransaction.currency,
                func.count(func.distinct(BankTransaction.id)),
                func.sum(BankTransaction.amount),
            )
            .join(
                WalletDeposit,
                WalletDeposit.id == BankTransaction.wallet_deposit_id,
            )
            .where(
                *common_filters,
                WalletDeposit.status == WalletDepositStatus.VERIFIED,
            )
            .group_by(
                BankTransaction.receiving_account_id,
                BankTransaction.currency,
            )
        )
    ).all()

    accounts = (
        await db.execute(
            select(
                ReceivingAccount.id,
                ReceivingAccount.label,
                ReceivingAccount.method,
            ).order_by(ReceivingAccount.label)
        )
    ).all()
    grouped = {
        account_id: {
            "account_id": str(account_id),
            "label": label,
            "method": method.value,
            "matched_transaction_count": 0,
            "totals": {},
            "order_payments": {},
            "wallet_deposits": {},
        }
        for account_id, label, method in accounts
    }

    for rows, target in (
        (order_rows, "order_payments"),
        (deposit_rows, "wallet_deposits"),
    ):
        for account_id, currency, count, amount in rows:
            account = grouped.get(account_id)
            if account is None:
                continue
            value = account[target].setdefault(
                currency, {"count": 0, "amount": 0}
            )
            value["count"] += count
            value["amount"] += amount or 0
            account["matched_transaction_count"] += count
            total = account["totals"].setdefault(
                currency, {"count": 0, "amount": 0}
            )
            total["count"] += count
            total["amount"] += amount or 0

    result = []
    for account in grouped.values():
        result.append({
            "account_id": account["account_id"],
            "label": account["label"],
            "method": account["method"],
            "matched_transaction_count": account["matched_transaction_count"],
            "totals_by_currency": [
                {
                    "currency": currency,
                    "count": values["count"],
                    "amount": str(values["amount"]),
                }
                for currency, values in sorted(account["totals"].items())
            ],
            "funding_breakdown": {
                key: [
                    {
                        "currency": currency,
                        "count": values["count"],
                        "amount": str(values["amount"]),
                    }
                    for currency, values in sorted(account[key].items())
                ]
                for key in ("order_payments", "wallet_deposits")
            },
        })
    return result


def _period_dates(
    period: str,
    start_date: date | None,
    end_date: date | None,
    today: date,
) -> tuple[date, date]:
    if period == "day":
        return today, today

    if period == "week":
        start = today - timedelta(days=today.weekday())
        return start, start + timedelta(days=6)

    if period == "month":
        start = today.replace(day=1)
        next_month = (
            start.replace(year=start.year + 1, month=1)
            if start.month == 12
            else start.replace(month=start.month + 1)
        )
        return start, next_month - timedelta(days=1)

    if period == "year":
        return date(today.year, 1, 1), date(today.year, 12, 31)

    if period == "custom":
        if start_date is None or end_date is None:
            raise HTTPException(
                400, "Custom reports require start_date and end_date."
            )
        if start_date > end_date:
            raise HTTPException(400, "start_date cannot be after end_date.")
        if (end_date - start_date).days > 1825:
            raise HTTPException(400, "Custom report range cannot exceed five years.")
        return start_date, end_date

    raise HTTPException(400, "period must be day, week, month, year, or custom.")


def _bucket_granularity(period: str, start: date, end: date) -> str:
    if period == "day":
        return "hour"
    if period == "year":
        return "month"
    if period == "custom" and (end - start).days > 62:
        return "month"
    return "day"


def _bucket_key(value: datetime) -> datetime:
    return value.replace(tzinfo=None) if value.tzinfo else value


def _bucket_starts(
    start: datetime,
    end: datetime,
    granularity: str,
) -> list[datetime]:
    cursor = start.replace(tzinfo=None)
    end_naive = end.replace(tzinfo=None)
    result = []

    if granularity == "hour":
        cursor = cursor.replace(minute=0, second=0, microsecond=0)
    elif granularity == "day":
        cursor = cursor.replace(hour=0, minute=0, second=0, microsecond=0)
    else:
        cursor = cursor.replace(
            month=1 if cursor.month == 1 else cursor.month,
            day=1,
            hour=0,
            minute=0,
            second=0,
            microsecond=0,
        )

    while cursor < end_naive:
        result.append(cursor)

        if granularity == "hour":
            cursor += timedelta(hours=1)
        elif granularity == "day":
            cursor += timedelta(days=1)
        elif cursor.month == 12:
            cursor = cursor.replace(year=cursor.year + 1, month=1)
        else:
            cursor = cursor.replace(month=cursor.month + 1)

    return result


@router.get("")
async def get_admin_report(
    db: DbSession,
    admin: CurrentAdmin,
    period: Literal["day", "week", "month", "year", "custom"] = "month",
    start_date: date | None = None,
    end_date: date | None = None,
):
    now = datetime.now(REPORTING_TIMEZONE)

    report_start, report_end = _period_dates(
        period, start_date, end_date, now.date()
    )

    start_at = datetime.combine(report_start, time.min, REPORTING_TIMEZONE)
    end_at = datetime.combine(
        report_end + timedelta(days=1), time.min, REPORTING_TIMEZONE
    )

    # Super Admin and Support see all orders. Regular Admins see assigned orders.
    order_ids = select(Order.id)

    if admin.role in (AdminRole.ADMIN, AdminRole.ADMIN.value):
        if admin.telegram_id is None:
            order_ids = order_ids.where(false())
        else:
            order_ids = (
                order_ids
                .join(OrderAssignment, OrderAssignment.order_id == Order.id)
                .where(
                    OrderAssignment.assigned_admin_telegram_id == admin.telegram_id
                )
            )

    scoped_order = Order.id.in_(order_ids)
    period_order_filters = (
        scoped_order,
        Order.created_at >= start_at,
        Order.created_at < end_at,
    )

    granularity = _bucket_granularity(period, report_start, report_end)
    local_order_time = func.timezone(
        REPORTING_TIMEZONE.key, Order.created_at
    )
    order_bucket = func.date_trunc(granularity, local_order_time)

    # Orders created during the selected period.
    order_total = await db.scalar(
        select(func.count(Order.id)).where(*period_order_filters)
    ) or 0

    order_status_rows = (
        await db.execute(
            select(Order.status, func.count(Order.id))
            .where(*period_order_filters)
            .group_by(Order.status)
        )
    ).all()

    order_statuses = {
        status.value: count for status, count in order_status_rows
    }

    order_trend_rows = (
        await db.execute(
            select(order_bucket, func.count(Order.id))
            .where(*period_order_filters)
            .group_by(order_bucket)
            .order_by(order_bucket)
        )
    ).all()

    order_counts = {
        _bucket_key(bucket): count for bucket, count in order_trend_rows
    }

    # Customers are counted uniquely, not once per order.
    total_customers = await db.scalar(
        select(func.count(func.distinct(Order.customer_id))).where(
            *period_order_filters
        )
    ) or 0

    new_customers = await db.scalar(
        select(func.count(func.distinct(Customer.id)))
        .join(Order, Order.customer_id == Customer.id)
        .where(
            scoped_order,
            Customer.created_at >= start_at,
            Customer.created_at < end_at,
        )
    ) or 0

    local_customer_time = func.timezone(
        REPORTING_TIMEZONE.key, Customer.created_at
    )
    customer_bucket = func.date_trunc(granularity, local_customer_time)

    customer_trend_rows = (
        await db.execute(
            select(customer_bucket, func.count(func.distinct(Customer.id)))
            .join(Order, Order.customer_id == Customer.id)
            .where(
                scoped_order,
                Customer.created_at >= start_at,
                Customer.created_at < end_at,
            )
            .group_by(customer_bucket)
            .order_by(customer_bucket)
        )
    ).all()

    customer_counts = {
        _bucket_key(bucket): count
        for bucket, count in customer_trend_rows
    }

    # Top products count units sold only on paid, processing, or completed orders.
    product_rows = (
        await db.execute(
            select(
                OrderItem.product_name,
                func.sum(OrderItem.quantity).label("units_sold"),
                func.count(func.distinct(Order.id)).label("order_count"),
            )
            .join(Order, Order.id == OrderItem.order_id)
            .where(
                scoped_order,
                Order.created_at >= start_at,
                Order.created_at < end_at,
                Order.status.in_(SALES_STATUSES),
            )
            .group_by(OrderItem.product_name)
            .order_by(func.sum(OrderItem.quantity).desc())
            .limit(10)
        )
    ).all()

    result = {
        "timezone": REPORTING_TIMEZONE.key,
        "period": period,
        "start_date": report_start.isoformat(),
        "end_date": report_end.isoformat(),
        "generated_at": now.isoformat(),
        "summary": {
            "orders": order_total,
            "total_customers": total_customers,
            "new_customers": new_customers,
        },
        "order_statuses": order_statuses,
        "trends": {
            "granularity": granularity,
            "orders": [],
            "new_customers": [],
        },
        "top_products": [
            {
                "product_name": name,
                "units_sold": int(units or 0),
                "order_count": int(order_count or 0),
            }
            for name, units, order_count in product_rows
        ],
        "financial": None,
    }

    bucket_starts = _bucket_starts(start_at, end_at, granularity)

    result["trends"]["orders"] = [
        {
            "bucket": bucket.replace(tzinfo=REPORTING_TIMEZONE).isoformat(),
            "count": order_counts.get(bucket, 0),
        }
        for bucket in bucket_starts
    ]

    result["trends"]["new_customers"] = [
        {
            "bucket": bucket.replace(tzinfo=REPORTING_TIMEZONE).isoformat(),
            "count": customer_counts.get(bucket, 0),
        }
        for bucket in bucket_starts
    ]

    # Support has no financial reporting permission.
    if has_permission(admin.role, Permission.PAYMENTS_REVIEW):
        # Actual receipts use the bank transaction timestamp and amount.
        transaction_time = func.coalesce(
            BankTransaction.occurred_at,
            BankTransaction.received_at,
        )
        local_transaction_time = func.timezone(
            REPORTING_TIMEZONE.key, transaction_time
        )
        receipt_bucket = func.date_trunc(
            granularity, local_transaction_time
        )

        receipt_rows = (
            await db.execute(
                select(
                    receipt_bucket,
                    BankTransaction.currency,
                    func.sum(BankTransaction.amount),
                )
                .join(Payment, Payment.id == BankTransaction.payment_id)
                .join(Order, Order.id == Payment.order_id)
                .where(
                    scoped_order,
                    Payment.status == PaymentStatus.VERIFIED,
                    BankTransaction.status == BankTransactionStatus.MATCHED,
                    transaction_time >= start_at,
                    transaction_time < end_at,
                )
                .group_by(receipt_bucket, BankTransaction.currency)
                .order_by(receipt_bucket)
            )
        ).all()

        receipt_currencies = sorted({currency for _, currency, _ in receipt_rows})
        receipt_values = {
            (_bucket_key(bucket), currency): str(amount or 0)
            for bucket, currency, amount in receipt_rows
        }

        receipt_trend = []
        for currency in receipt_currencies:
            for bucket in bucket_starts:
                receipt_trend.append({
                    "bucket": bucket.replace(
                        tzinfo=REPORTING_TIMEZONE
                    ).isoformat(),
                    "currency": currency,
                    "amount": receipt_values.get((bucket, currency), "0"),
                })

        receipt_totals_rows = (
            await db.execute(
                select(
                    BankTransaction.currency,
                    func.sum(BankTransaction.amount),
                )
                .join(Payment, Payment.id == BankTransaction.payment_id)
                .join(Order, Order.id == Payment.order_id)
                .where(
                    scoped_order,
                    Payment.status == PaymentStatus.VERIFIED,
                    BankTransaction.status == BankTransactionStatus.MATCHED,
                    transaction_time >= start_at,
                    transaction_time < end_at,
                )
                .group_by(BankTransaction.currency)
            )
        ).all()

        verified_payment_count = await db.scalar(
            select(func.count(Payment.id))
            .join(Order, Order.id == Payment.order_id)
            .where(
                scoped_order,
                Payment.status == PaymentStatus.VERIFIED,
                Payment.verified_at >= start_at,
                Payment.verified_at < end_at,
            )
        ) or 0

        payment_method_rows = (
            await db.execute(
                select(Payment.method, func.count(Payment.id))
                .join(Order, Order.id == Payment.order_id)
                .where(
                    scoped_order,
                    Payment.status == PaymentStatus.VERIFIED,
                    Payment.verified_at >= start_at,
                    Payment.verified_at < end_at,
                )
                .group_by(Payment.method)
            )
        ).all()

        override_rows = (
            await db.execute(
                select(
                    Payment.currency,
                    func.count(Payment.id),
                    func.sum(Payment.amount),
                )
                .join(Order, Order.id == Payment.order_id)
                .where(
                    scoped_order,
                    Payment.status == PaymentStatus.VERIFIED,
                    Payment.verification_method == VerificationMethod.OVERRIDE,
                    Payment.verified_at >= start_at,
                    Payment.verified_at < end_at,
                )
                .group_by(Payment.currency)
            )
        ).all()

        pending_reviews = await db.scalar(
            select(func.count(Payment.id))
            .join(Order, Order.id == Payment.order_id)
            .where(
                scoped_order,
                Payment.status.in_([
                    PaymentStatus.PENDING,
                    PaymentStatus.NEEDS_REVIEW,
                ]),
                Payment.created_at >= start_at,
                Payment.created_at < end_at,
            )
        ) or 0

        result["financial"] = {
            "verified_payment_count": verified_payment_count,
            "pending_payment_reviews": pending_reviews,
            "matched_bank_receipts": [
                {"currency": currency, "amount": str(amount or 0)}
                for currency, amount in receipt_totals_rows
            ],
            "receipt_trend": receipt_trend,
            "payment_methods": [
                {"method": method.value, "count": count}
                for method, count in payment_method_rows
            ],
            "manual_overrides": [
                {
                    "currency": currency,
                    "count": count,
                    "approved_expected_amount": str(amount or 0),
                }
                for currency, count, amount in override_rows
            ],
        }

        result["financial"]["wallet"] = await _wallet_financial_summary(
            db, start_at, end_at
        )
        result["financial"]["receiving_accounts"] = (
            await _receiving_account_reconciliation(
                db, start_at, end_at, scoped_order
            )
        )

    return result

@router.get("/wallet-balances")
async def get_wallet_balances(
    db: DbSession,
    admin: CurrentAdmin,
    search: str = Query(default="", max_length=100),
    currency: str | None = Query(default=None, min_length=3, max_length=3),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    if not has_permission(admin.role, Permission.PAYMENTS_REVIEW):
        raise HTTPException(
            403, "You do not have permission to view wallet balances."
        )

    filters = []
    search_term = search.strip()
    if search_term:
        pattern = f"%{search_term}%"
        filters.append(
            or_(
                Customer.full_name.ilike(pattern),
                cast(Customer.telegram_id, String).ilike(pattern),
            )
        )

    if currency:
        filters.append(WalletAccount.currency == currency.strip().upper())

    base_query = (
        select(WalletAccount)
        .join(Customer, Customer.id == WalletAccount.customer_id)
        .where(*filters)
    )
    total = await db.scalar(
        select(func.count()).select_from(base_query.subquery())
    ) or 0

    rows = (
        await db.execute(
            select(
                WalletAccount,
                Customer.full_name,
                Customer.telegram_id,
            )
            .join(Customer, Customer.id == WalletAccount.customer_id)
            .where(*filters)
            .order_by(Customer.full_name.asc(), WalletAccount.currency.asc())
            .limit(limit)
            .offset(offset)
        )
    ).all()

    return {
        "items": [
            {
                "customer_id": str(account.customer_id),
                "customer_name": customer_name,
                "telegram_id": telegram_id,
                "currency": account.currency,
                "balance": str(account.balance),
            }
            for account, customer_name, telegram_id in rows
        ],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.get("/wallet-transactions")
async def get_wallet_transactions(
    db: DbSession,
    admin: CurrentAdmin,
    search: str = Query(default="", max_length=100),
    transaction_type: WalletTransactionType | None = None,
    source_type: str | None = Query(default=None, min_length=1, max_length=30),
    currency: str | None = Query(default=None, min_length=3, max_length=3),
    start_date: date | None = None,
    end_date: date | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    if not has_permission(admin.role, Permission.PAYMENTS_REVIEW):
        raise HTTPException(
            403, "You do not have permission to view wallet transactions."
        )

    if (start_date is None) != (end_date is None):
        raise HTTPException(400, "Provide both start_date and end_date.")
    if start_date is not None and end_date is not None:
        if start_date > end_date:
            raise HTTPException(400, "start_date cannot be after end_date.")
        if (end_date - start_date).days > 1825:
            raise HTTPException(400, "Date range cannot exceed five years.")

    filters = []
    search_term = search.strip()
    if search_term:
        pattern = f"%{search_term}%"
        filters.append(
            or_(
                Customer.full_name.ilike(pattern),
                cast(Customer.telegram_id, String).ilike(pattern),
            )
        )

    if transaction_type is not None:
        filters.append(WalletTransaction.transaction_type == transaction_type)
    if source_type is not None:
        source_type = source_type.strip()
        if not source_type:
            raise HTTPException(400, "source_type cannot be empty.")
        filters.append(WalletTransaction.source_type == source_type)
    if currency is not None:
        filters.append(WalletTransaction.currency == currency.strip().upper())
    if start_date is not None and end_date is not None:
        start_at = datetime.combine(start_date, time.min, REPORTING_TIMEZONE)
        end_at = datetime.combine(
            end_date + timedelta(days=1), time.min, REPORTING_TIMEZONE
        )
        filters.extend((
            WalletTransaction.created_at >= start_at,
            WalletTransaction.created_at < end_at,
        ))

    base_query = (
        select(WalletTransaction)
        .join(
            WalletAccount,
            WalletAccount.id == WalletTransaction.wallet_account_id,
        )
        .join(Customer, Customer.id == WalletAccount.customer_id)
        .where(*filters)
    )
    total = await db.scalar(
        select(func.count()).select_from(base_query.subquery())
    ) or 0

    rows = (
        await db.execute(
            select(
                WalletTransaction,
                WalletAccount.customer_id,
                Customer.full_name,
                Customer.telegram_id,
                Customer.telegram_username,
                AdminUser.full_name,
            )
            .join(
                WalletAccount,
                WalletAccount.id == WalletTransaction.wallet_account_id,
            )
            .join(Customer, Customer.id == WalletAccount.customer_id)
            .outerjoin(AdminUser, AdminUser.id == WalletTransaction.created_by)
            .where(*filters)
            .order_by(
                WalletTransaction.created_at.desc(),
                WalletTransaction.id.desc(),
            )
            .limit(limit)
            .offset(offset)
        )
    ).all()

    return {
        "items": [
            {
                "id": str(transaction.id),
                "customer_id": str(customer_id),
                "customer_name": customer_name,
                "telegram_id": telegram_id,
                "telegram_username": telegram_username,
                "transaction_type": transaction.transaction_type.value,
                "amount": str(transaction.amount),
                "balance_after": str(transaction.balance_after),
                "currency": transaction.currency,
                "source_type": transaction.source_type,
                "source_id": (
                    str(transaction.source_id)
                    if transaction.source_id is not None
                    else None
                ),
                "note": transaction.note,
                "created_by": (
                    str(transaction.created_by)
                    if transaction.created_by is not None
                    else None
                ),
                "created_by_name": creator_name,
                "created_at": transaction.created_at.isoformat(),
            }
            for (
                transaction,
                customer_id,
                customer_name,
                telegram_id,
                telegram_username,
                creator_name,
            ) in rows
        ],
        "total": total,
        "limit": limit,
        "offset": offset,
    }

@router.get("/campaigns")
async def get_campaign_reports(
    db: DbSession,
    admin: CurrentAdmin,
    search: str = Query(default="", max_length=100),
    campaign_type: CampaignType | None = None,
    currency: str | None = Query(default=None, min_length=3, max_length=3),
    start_date: date | None = None,
    end_date: date | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    if not has_permission(admin.role, Permission.CAMPAIGNS_MANAGE):
        raise HTTPException(
            403, "You do not have permission to view campaign reports."
        )

    if (start_date is None) != (end_date is None):
        raise HTTPException(400, "Provide both start_date and end_date.")
    if start_date is not None and end_date is not None:
        if start_date > end_date:
            raise HTTPException(400, "start_date cannot be after end_date.")
        if (end_date - start_date).days > 1825:
            raise HTTPException(400, "Date range cannot exceed five years.")

    filters = [RewardCampaign.campaign_type != CampaignType.LUCKY_DRAW]
    search_term = search.strip()
    if search_term:
        filters.append(RewardCampaign.name.ilike(f"%{search_term}%"))
    if campaign_type is not None:
        filters.append(RewardCampaign.campaign_type == campaign_type)
    if currency is not None:
        filters.append(RewardCampaign.currency == currency.strip().upper())

    period_start = period_end = None
    if start_date is not None and end_date is not None:
        period_start = datetime.combine(
            start_date, time.min, REPORTING_TIMEZONE
        )
        period_end = datetime.combine(
            end_date + timedelta(days=1), time.min, REPORTING_TIMEZONE
        )
        filters.extend((
            RewardCampaign.starts_at < period_end,
            (RewardCampaign.ends_at.is_(None))
            | (RewardCampaign.ends_at >= period_start),
        ))

    campaign_query = select(RewardCampaign).where(*filters)
    total = await db.scalar(
        select(func.count()).select_from(campaign_query.subquery())
    ) or 0
    campaigns = (
        await db.scalars(
            campaign_query
            .order_by(RewardCampaign.created_at.desc(), RewardCampaign.id.desc())
            .limit(limit)
            .offset(offset)
        )
    ).all()

    if not campaigns:
        return {"items": [], "total": total, "limit": limit, "offset": offset}

    campaign_ids = [campaign.id for campaign in campaigns]
    activity_filters = [RewardClaim.campaign_id.in_(campaign_ids)]
    transaction_filters = [RewardTransaction.campaign_id.in_(campaign_ids)]
    if period_start is not None and period_end is not None:
        activity_filters.extend((
            RewardClaim.created_at >= period_start,
            RewardClaim.created_at < period_end,
        ))
        transaction_filters.extend((
            RewardTransaction.created_at >= period_start,
            RewardTransaction.created_at < period_end,
        ))

    claim_rows = (
        await db.execute(
            select(
                RewardClaim.campaign_id,
                RewardClaim.status,
                func.count(RewardClaim.id),
            )
            .where(*activity_filters)
            .group_by(RewardClaim.campaign_id, RewardClaim.status)
        )
    ).all()
    claims_by_campaign = {}
    for campaign_id, status, count in claim_rows:
        claims_by_campaign.setdefault(campaign_id, {})[status.value] = count

    transaction_rows = (
        await db.execute(
            select(
                RewardTransaction.campaign_id,
                RewardTransaction.transaction_type,
                RewardTransaction.currency,
                func.count(RewardTransaction.id),
                func.sum(RewardTransaction.amount),
            )
            .where(*transaction_filters)
            .group_by(
                RewardTransaction.campaign_id,
                RewardTransaction.transaction_type,
                RewardTransaction.currency,
            )
        )
    ).all()
    transactions_by_campaign = {}
    for campaign_id, transaction_type, transaction_currency, count, amount in transaction_rows:
        transactions_by_campaign.setdefault(campaign_id, []).append({
            "transaction_type": transaction_type.value,
            "currency": transaction_currency,
            "count": count,
            "gross_amount": str(amount or 0),
        })

    referral_campaign_ids = [
        campaign.id
        for campaign in campaigns
        if campaign.campaign_type == CampaignType.REFERRAL
    ]
    referrals_by_campaign = {}
    if referral_campaign_ids:
        referral_rows = (
            await db.execute(
                select(
                    Referral.campaign_id,
                    Referral.status,
                    func.count(Referral.id),
                )
                .where(Referral.campaign_id.in_(referral_campaign_ids))
                .group_by(Referral.campaign_id, Referral.status)
            )
        ).all()
        for campaign_id, status, count in referral_rows:
            referrals_by_campaign.setdefault(campaign_id, {})[status.value] = count

    milestone_campaign_ids = [
        campaign.id
        for campaign in campaigns
        if (
            campaign.campaign_type == CampaignType.MILESTONE
            and campaign.minimum_paid_orders >= 1
        )
    ]
    milestones_by_campaign = {}
    if milestone_campaign_ids:
        completion_rank = func.row_number().over(
            partition_by=(Order.customer_id, RewardCampaign.id),
            order_by=(Order.completed_at, Order.id),
        ).label("completion_rank")
        completed_order_count = func.count(Order.id).over(
            partition_by=(Order.customer_id, RewardCampaign.id)
        ).label("completed_order_count")

        ranked_orders = (
            select(
                RewardCampaign.id.label("campaign_id"),
                Order.customer_id.label("customer_id"),
                Order.id.label("order_id"),
                Order.completed_at.label("completed_at"),
                completion_rank,
                completed_order_count,
            )
            .join(
                Order,
                (Order.status == OrderStatus.COMPLETED)
                & Order.completed_at.is_not(None)
                & (Order.completed_at >= RewardCampaign.starts_at)
                & (Order.currency == RewardCampaign.currency),
            )
            .join(Customer, Customer.id == Order.customer_id)
            .where(
                RewardCampaign.id.in_(milestone_campaign_ids),
                Customer.is_blocked.is_(False),
                (RewardCampaign.ends_at.is_(None))
                | (Order.completed_at < RewardCampaign.ends_at),
            )
            .subquery()
        )

        progress_rows = (
            await db.execute(
                select(
                    ranked_orders.c.campaign_id,
                    ranked_orders.c.customer_id,
                    ranked_orders.c.order_id,
                    ranked_orders.c.completed_at,
                    ranked_orders.c.completed_order_count,
                    RewardCampaign.minimum_paid_orders,
                )
                .join(
                    RewardCampaign,
                    RewardCampaign.id == ranked_orders.c.campaign_id,
                )
                .where(
                    (ranked_orders.c.completion_rank
                     == RewardCampaign.minimum_paid_orders)
                    | (
                        (ranked_orders.c.completed_order_count
                         < RewardCampaign.minimum_paid_orders)
                        & (
                            ranked_orders.c.completion_rank
                            == ranked_orders.c.completed_order_count
                        )
                    )
                )
            )
        ).all()

        progress_customer_ids = {row.customer_id for row in progress_rows}
        progress_campaign_ids = {row.campaign_id for row in progress_rows}
        latest_claims = {}
        if progress_customer_ids and progress_campaign_ids:
            claims = (
                await db.scalars(
                    select(RewardClaim)
                    .where(
                        tuple_(
                            RewardClaim.campaign_id,
                            RewardClaim.customer_id,
                        ).in_({
                            (row.campaign_id, row.customer_id)
                            for row in progress_rows
                        })
                    )
                    .order_by(
                        RewardClaim.claimed_at.desc(),
                        RewardClaim.id.desc(),
                    )
                )
            ).all()
            for claim in claims:
                latest_claims.setdefault(
                    (claim.campaign_id, claim.customer_id), claim
                )

        allocated_statuses = (
            RewardClaimStatus.RESERVED,
            RewardClaimStatus.APPROVED,
            RewardClaimStatus.AWARDED,
            RewardClaimStatus.REDEEMED,
            RewardClaimStatus.FULFILLED,
        )
        winner_rows = (
            await db.execute(
                select(
                    RewardClaim.campaign_id,
                    func.count(RewardClaim.id),
                )
                .where(
                    RewardClaim.campaign_id.in_(milestone_campaign_ids),
                    RewardClaim.status.in_(allocated_statuses),
                )
                .group_by(RewardClaim.campaign_id)
            )
        ).all()
        winner_counts = dict(winner_rows)
        campaign_lookup = {
            campaign.id: campaign for campaign in campaigns
        }

        for row in progress_rows:
            campaign = campaign_lookup[row.campaign_id]
            claim = latest_claims.get((row.campaign_id, row.customer_id))
            reached_threshold = (
                row.completed_order_count >= row.minimum_paid_orders
            )
            allocated_count = winner_counts.get(row.campaign_id, 0)
            remaining_budget = (
                campaign.budget_limit
                - campaign.reserved_budget
                - campaign.spent_budget
            )

            if claim is not None:
                allocation_status = (
                    "allocated"
                    if claim.status in allocated_statuses
                    else "claim_exists"
                )
            elif (
                campaign.max_winners is not None
                and allocated_count >= campaign.max_winners
            ):
                allocation_status = "winner_limit_reached"
            elif not campaign.is_active:
                allocation_status = "campaign_inactive"
            elif reached_threshold and campaign.reward_cost > remaining_budget:
                allocation_status = "budget_blocked"
            elif reached_threshold:
                allocation_status = "awaiting_allocation"
            else:
                allocation_status = "in_progress"

            summary = milestones_by_campaign.setdefault(
                row.campaign_id,
                {"customers_tracked": 0, "allocation_statuses": {}},
            )
            summary["customers_tracked"] += 1
            statuses = summary["allocation_statuses"]
            statuses[allocation_status] = statuses.get(allocation_status, 0) + 1

    items = []
    for campaign in campaigns:
        remaining_budget = (
            campaign.budget_limit
            - campaign.reserved_budget
            - campaign.spent_budget
        )
        item = {
            "id": str(campaign.id),
            "name": campaign.name,
            "description": campaign.description,
            "campaign_type": campaign.campaign_type.value,
            "reward_type": campaign.reward_type.value,
            "currency": campaign.currency,
            "reward_value": str(campaign.reward_value),
            "reward_cost": str(campaign.reward_cost),
            "reward_product_id": (
                str(campaign.reward_product_id)
                if campaign.reward_product_id is not None
                else None
            ),
            "reward_quantity": campaign.reward_quantity,
            "minimum_paid_orders": campaign.minimum_paid_orders,
            "referrals_required": campaign.referrals_required,
            "max_claims": campaign.max_claims,
            "max_winners": campaign.max_winners,
            "is_active": campaign.is_active,
            "starts_at": campaign.starts_at.isoformat(),
            "ends_at": (
                campaign.ends_at.isoformat()
                if campaign.ends_at is not None
                else None
            ),
            "created_at": campaign.created_at.isoformat(),
            "budget_snapshot": {
                "budget_limit": str(campaign.budget_limit),
                "reserved_budget": str(campaign.reserved_budget),
                "spent_budget": str(campaign.spent_budget),
                "remaining_budget": str(remaining_budget),
            },
            "claim_activity": claims_by_campaign.get(campaign.id, {}),
            "reward_transaction_activity": transactions_by_campaign.get(
                campaign.id, []
            ),
        }
        if campaign.campaign_type == CampaignType.REFERRAL:
            referral_statuses = referrals_by_campaign.get(campaign.id, {})
            item["referral_progress_snapshot"] = {
                "referrals_required": campaign.referrals_required,
                "total_referrals": sum(referral_statuses.values()),
                "status_counts": referral_statuses,
                "qualified_or_rewarded": (
                    referral_statuses.get(ReferralStatus.QUALIFIED.value, 0)
                    + referral_statuses.get(ReferralStatus.REWARDED.value, 0)
                ),
            }
        if campaign.campaign_type == CampaignType.MILESTONE:
            item["milestone_progress_snapshot"] = milestones_by_campaign.get(
                campaign.id,
                {"customers_tracked": 0, "allocation_statuses": {}},
            )
        items.append(item)

    return {"items": items, "total": total, "limit": limit, "offset": offset}
