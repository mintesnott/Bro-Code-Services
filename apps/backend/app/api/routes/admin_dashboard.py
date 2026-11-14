from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends
from sqlalchemy import false, func, select

from app.api.deps import CurrentAdmin, DbSession, require_permission
from app.core.permissions import AdminRole, Permission, has_permission
from app.models import (
    BankTransaction,
    BankTransactionStatus,
    Customer,
    Order,
    OrderAssignment,
    OrderStatus,
    Payment,
    PaymentStatus,
    VerificationMethod,
)

router = APIRouter(
    prefix="/admin/dashboard",
    tags=["admin: dashboard"],
    dependencies=[Depends(require_permission(Permission.ORDERS_VIEW))],
)

REPORTING_TIMEZONE = ZoneInfo("Africa/Addis_Ababa")


@router.get("/summary")
async def dashboard_summary(admin: CurrentAdmin, db: DbSession):
    now = datetime.now(REPORTING_TIMEZONE)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    tomorrow_start = today_start + timedelta(days=1)

    # Regular admins see only orders assigned to their Telegram account.
    order_ids = select(Order.id)

    if admin.role == AdminRole.ADMIN or admin.role == AdminRole.ADMIN.value:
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

    order_scope = Order.id.in_(order_ids)

    total_orders = await db.scalar(
        select(func.count(Order.id)).where(order_scope)
    ) or 0

    orders_today = await db.scalar(
        select(func.count(Order.id)).where(
            order_scope,
            Order.created_at >= today_start,
            Order.created_at < tomorrow_start,
        )
    ) or 0

    status_rows = (
        await db.execute(
            select(Order.status, func.count(Order.id))
            .where(order_scope)
            .group_by(Order.status)
        )
    ).all()

    status_counts = {
        status.value: count for status, count in status_rows
    }

    if admin.role == AdminRole.ADMIN or admin.role == AdminRole.ADMIN.value:
        total_customers = await db.scalar(
            select(func.count(func.distinct(Order.customer_id)))
            .where(order_scope)
        ) or 0

        new_customers_today = await db.scalar(
            select(func.count(func.distinct(Customer.id)))
            .join(Order, Order.customer_id == Customer.id)
            .where(
                order_scope,
                Customer.created_at >= today_start,
                Customer.created_at < tomorrow_start,
            )
        ) or 0
    else:
        total_customers = await db.scalar(
            select(func.count(Customer.id))
        ) or 0

        new_customers_today = await db.scalar(
            select(func.count(Customer.id)).where(
                Customer.created_at >= today_start,
                Customer.created_at < tomorrow_start,
            )
        ) or 0

    recent_rows = (
        await db.execute(
            select(Order, Customer.full_name)
            .join(Customer, Customer.id == Order.customer_id)
            .where(order_scope)
            .order_by(Order.created_at.desc())
            .limit(5)
        )
    ).all()

    recent_orders = [
        {
            "order_number": order.order_number,
            "customer_name": customer_name,
            "status": order.status.value,
            "total_amount": str(order.total_amount),
            "currency": order.currency,
            "created_at": order.created_at.isoformat(),
        }
        for order, customer_name in recent_rows
    ]

    payment_metrics = None

    if has_permission(admin.role, Permission.PAYMENTS_REVIEW):
        verified_count = await db.scalar(
            select(func.count(Payment.id)).where(
                Payment.order_id.in_(order_ids),
                Payment.status == PaymentStatus.VERIFIED,
            )
        ) or 0

        pending_reviews = await db.scalar(
            select(func.count(Payment.id)).where(
                Payment.order_id.in_(order_ids),
                Payment.status.in_([
                    PaymentStatus.PENDING,
                    PaymentStatus.NEEDS_REVIEW,
                ]),
            )
        ) or 0

        # Only matched bank transactions count as evidenced bank receipts.
        received_rows = (
            await db.execute(
                select(
                    BankTransaction.currency,
                    func.sum(BankTransaction.amount),
                )
                .join(Payment, Payment.id == BankTransaction.payment_id)
                .where(
                    Payment.order_id.in_(order_ids),
                    Payment.status == PaymentStatus.VERIFIED,
                    BankTransaction.status == BankTransactionStatus.MATCHED,
                )
                .group_by(BankTransaction.currency)
            )
        ).all()

        # Overrides are approved payments without bank transaction evidence.
        override_rows = (
            await db.execute(
                select(
                    Payment.currency,
                    func.count(Payment.id),
                    func.sum(Payment.amount),
                )
                .where(
                    Payment.order_id.in_(order_ids),
                    Payment.status == PaymentStatus.VERIFIED,
                    Payment.verification_method == VerificationMethod.OVERRIDE,
                )
                .group_by(Payment.currency)
            )
        ).all()

        payment_metrics = {
            "verified_payment_count": verified_count,
            "pending_payment_reviews": pending_reviews,
            "matched_bank_receipts": [
                {"currency": currency, "amount": str(amount or 0)}
                for currency, amount in received_rows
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

    return {
        "timezone": "Africa/Addis_Ababa",
        "generated_at": now.isoformat(),
        "customers": {
            "total": total_customers,
            "new_today": new_customers_today,
        },
        "orders": {
            "total": total_orders,
            "today": orders_today,
            "status_counts": status_counts,
            "recent": recent_orders,
        },
        "payments": payment_metrics,
    }
