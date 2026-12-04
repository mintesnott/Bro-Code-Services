from datetime import date, datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import String, cast, false, func, or_, select

from app.api.deps import CurrentAdmin, DbSession, require_permission
from app.core.permissions import AdminRole, Permission, has_permission
from app.models import (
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
