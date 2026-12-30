import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import String, cast, func, or_, select
from sqlalchemy.orm import selectinload

from app.api.deps import CurrentAdmin, DbSession, require_permission
from app.core.permissions import Permission
from app.models import (
    AdminUser,
    Customer,
    Order,
    OrderAssignment,
    OrderStatus,
    Payment,
    PaymentStatus,
)
from app.models.order import FulfillmentStatus, OrderItem
from app.models.rewards import RewardCampaign, RewardClaim
from app.models.wallet import WalletTransactionType
from app.schemas.order import CustomerOut, OrderItemOut, OrderOut
from app.schemas.payment import (
    AdminIdentityOut,
    AppliedRewardOut,
    LatestPaymentOut,
    OrderAdminDetail,
    OrderAdminListOut,
    OrderAdminPageOut,
    PaymentAdminOut,
)
from app.services.milestones import qualify_milestone_rewards_for_completed_order
from app.services.orders import (
    ALLOWED_TRANSITIONS,
    expire_if_due,
    expire_stale_orders,
    load_order,
    lock_row,
    now_utc,
)
from app.services.public_activity import (
    enqueue_order_public_activity,
    enqueue_public_activity,
)
from app.services.referrals import qualify_referrals_for_completed_order
from app.services.rewards import release_order_discount
from app.services.wallet import (
    get_or_create_wallet_account,
    post_wallet_transaction,
)
from app.services.wallet_transaction_notifications import (
    enqueue_wallet_transaction_notification,
)

router = APIRouter(prefix="/admin/orders", tags=["admin: orders"])


class OrderStatusUpdate(BaseModel):
    status: OrderStatus


def _order_scope_filters(admin: CurrentAdmin):
    """Show unassigned orders and orders assigned to this Admin."""
    if admin.role == "admin":
        unassigned_order_ids = select(OrderAssignment.order_id)
        filters = [Order.id.not_in(unassigned_order_ids)]

        if admin.telegram_id is not None:
            assigned_order_ids = select(OrderAssignment.order_id).where(
                OrderAssignment.assigned_admin_telegram_id == admin.telegram_id
            )
            filters.append(Order.id.in_(assigned_order_ids))
            return [or_(*filters)]

        return filters

    if admin.role in ("super_admin", "support"):
        return []

    raise HTTPException(403, "Not authorized")


async def _ensure_order_access(db: DbSession, admin: CurrentAdmin, order_id):
    if admin.role in ("super_admin", "support"):
        return

    if admin.role != "admin":
        raise HTTPException(404, "Order not found")

    assigned_admin_id = await db.scalar(
        select(OrderAssignment.assigned_admin_telegram_id).where(
            OrderAssignment.order_id == order_id
        )
    )

    # Unassigned orders are available to all Admins.
    if assigned_admin_id is None:
        return

    if assigned_admin_id != admin.telegram_id:
        raise HTTPException(404, "Order not found")


def _latest_payment(payments):
    if not payments:
        return None
    payment = max(payments, key=lambda item: item.created_at)
    return LatestPaymentOut.model_validate(payment)


def _admin_identity(admin_user):
    return AdminIdentityOut.model_validate(admin_user) if admin_user else None


@router.get(
    "",
    response_model=OrderAdminPageOut,
    dependencies=[Depends(require_permission(Permission.ORDERS_VIEW))],
)
async def list_orders(
    db: DbSession,
    admin: CurrentAdmin,
    status: OrderStatus | None = None,
    search: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    await expire_stale_orders(db)
    await db.commit()

    filters = _order_scope_filters(admin)

    if status is not None:
        filters.append(Order.status == status)

    search_term = search.strip() if search else ""
    if search_term:
        pattern = f"%{search_term}%"
        filters.append(
            or_(
                Order.order_number.ilike(pattern),
                Customer.full_name.ilike(pattern),
                Customer.telegram_username.ilike(pattern),
                Customer.phone.ilike(pattern),
                cast(Customer.telegram_id, String).ilike(pattern),
            )
        )

    # Count uses exactly the same visibility and search filters as the list.
    count_stmt = (
        select(func.count(Order.id))
        .select_from(Order)
        .join(Customer, Customer.id == Order.customer_id)
        .where(*filters)
    )
    total = await db.scalar(count_stmt) or 0

    stmt = (
        select(Order)
        .join(Customer, Customer.id == Order.customer_id)
        .options(
            selectinload(Order.items),
            selectinload(Order.payments),
            selectinload(Order.customer),
        )
        .where(*filters)
        .order_by(Order.created_at.desc())
        .limit(limit)
        .offset(offset)
    )

    orders = list((await db.scalars(stmt)).all())

    if not orders:
        return OrderAdminPageOut(
            items=[],
            total=total,
            limit=limit,
            offset=offset,
        )

    order_ids = [order.id for order in orders]

    assignments = list(
        (
            await db.scalars(
                select(OrderAssignment).where(
                    OrderAssignment.order_id.in_(order_ids)
                )
            )
        ).all()
    )

    assignment_by_order = {
        item.order_id: item for item in assignments
    }
    telegram_ids = {
        item.assigned_admin_telegram_id for item in assignments
    }

    admin_users = []
    if telegram_ids:
        admin_users = list(
            (
                await db.scalars(
                    select(AdminUser).where(
                        AdminUser.telegram_id.in_(telegram_ids)
                    )
                )
            ).all()
        )

    admin_by_telegram = {
        item.telegram_id: item for item in admin_users
    }

    items = [
        OrderAdminListOut(
            **OrderOut.model_validate(order).model_dump(),
            customer=CustomerOut.model_validate(order.customer),
            latest_payment=_latest_payment(order.payments),
            assigned_admin=_admin_identity(
                admin_by_telegram.get(
                    assignment_by_order[order.id].assigned_admin_telegram_id
                )
            ) if order.id in assignment_by_order else None,
        )
        for order in orders
    ]

    return OrderAdminPageOut(
        items=items,
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{order_number}",
    response_model=OrderAdminDetail,
    dependencies=[Depends(require_permission(Permission.ORDERS_VIEW))],
)
async def order_detail(order_number: str, db: DbSession, admin: CurrentAdmin):
    order = await db.scalar(
        select(Order)
        .options(selectinload(Order.items))
        .where(Order.order_number == order_number.upper())
    )
    if not order:
        raise HTTPException(404, "Order not found")

    await _ensure_order_access(db, admin, order.id)

    customer = await db.get(Customer, order.customer_id)
    payments = list(
        (
            await db.scalars(
                select(Payment)
                .where(Payment.order_id == order.id)
                .order_by(Payment.created_at)
            )
        ).all()
    )

    reward_row = (
        await db.execute(
            select(RewardClaim, RewardCampaign)
            .join(RewardCampaign, RewardCampaign.id == RewardClaim.campaign_id)
            .where(RewardClaim.order_id == order.id)
        )
    ).first()

    applied_reward = None
    if reward_row is not None:
        claim, campaign = reward_row
        applied_reward = AppliedRewardOut(
            campaign_id=campaign.id,
            campaign_name=campaign.name,
            campaign_type=campaign.campaign_type,
            reward_type=campaign.reward_type,
            reward_value=campaign.reward_value,
            currency=campaign.currency,
            claim_status=claim.status,
            reserved_cost=claim.reserved_cost,
            actual_cost=claim.actual_cost,
        )

    assignment = await db.scalar(
        select(OrderAssignment).where(OrderAssignment.order_id == order.id)
    )
    assigned_user = None
    if assignment:
        assigned_user = await db.scalar(
            select(AdminUser).where(
                AdminUser.telegram_id == assignment.assigned_admin_telegram_id
            )
        )

    return OrderAdminDetail(
        **OrderOut.model_validate(order).model_dump(),
        customer=CustomerOut.model_validate(customer),
        payments=[PaymentAdminOut.model_validate(item) for item in payments],
        latest_payment=_latest_payment(payments),
        assigned_admin=_admin_identity(assigned_user),
        applied_reward=applied_reward,
    )


class OrderItemFulfillmentUpdate(BaseModel):
    status: FulfillmentStatus


@router.post(
    "/{order_number}/items/{item_id}/fulfillment",
    response_model=OrderItemOut,
    dependencies=[Depends(require_permission(Permission.ORDERS_MANAGE))],
)
async def change_item_fulfillment_status(
    order_number: str,
    item_id: uuid.UUID,
    payload: OrderItemFulfillmentUpdate,
    db: DbSession,
    admin: CurrentAdmin,
):
    order_id = await db.scalar(
        select(Order.id).where(Order.order_number == order_number.upper())
    )
    if not order_id:
        raise HTTPException(404, "Order not found")

    order = await lock_row(db, Order, order_id)
    await _ensure_order_access(db, admin, order.id)

    item = await db.scalar(
        select(OrderItem).where(
            OrderItem.id == item_id,
            OrderItem.order_id == order.id,
        )
    )
    if not item:
        raise HTTPException(404, "Order item not found")

    previous_fulfillment_status = item.fulfillment_status
    item.fulfillment_status = payload.status
    if (
        payload.status == FulfillmentStatus.DELIVERED
        and previous_fulfillment_status != FulfillmentStatus.DELIVERED
    ):
        await db.flush()
        remaining_items = await db.scalar(
            select(func.count(OrderItem.id)).where(
                OrderItem.order_id == order.id,
                OrderItem.fulfillment_status != FulfillmentStatus.DELIVERED,
            )
        )
        if remaining_items == 0:
            await enqueue_public_activity(
                db,
                f"delivery_completed:{order.id}",
                "delivery_completed",
                order_number=order.order_number,
            )
    await db.commit()
    await db.refresh(item)
    return OrderItemOut.model_validate(item)


@router.post(
    "/{order_number}/status",
    response_model=OrderOut,
    dependencies=[Depends(require_permission(Permission.ORDERS_MANAGE))],
)
async def change_status(
    order_number: str,
    payload: OrderStatusUpdate,
    db: DbSession,
    admin: CurrentAdmin,
):
    order_id = await db.scalar(
        select(Order.id).where(Order.order_number == order_number.upper())
    )
    if not order_id:
        raise HTTPException(404, "Order not found")

    order = await lock_row(db, Order, order_id)
    await _ensure_order_access(db, admin, order.id)
    await expire_if_due(db, order)

    if payload.status not in ALLOWED_TRANSITIONS[order.status]:
        raise HTTPException(
            409,
            f"Cannot move an order from {order.status.value} to {payload.status.value}",
        )

    if payload.status == OrderStatus.CANCELLED:
        open_claim = await db.scalar(
            select(Payment.id).where(
                Payment.order_id == order.id,
                Payment.status.in_(
                    (PaymentStatus.PENDING, PaymentStatus.NEEDS_REVIEW)
                ),
            )
        )
        if open_claim:
            raise HTTPException(
                409,
                "Resolve the pending payment (approve or reject) before cancelling",
            )

    previous_status = order.status

    if payload.status == OrderStatus.REFUNDED:
        verified_payments = list(
            (
                await db.scalars(
                    select(Payment)
                    .where(
                        Payment.order_id == order.id,
                        Payment.status == PaymentStatus.VERIFIED,
                    )
                    .with_for_update()
                )
            ).all()
        )

        if len(verified_payments) != 1:
            raise HTTPException(
                409,
                "A refund requires exactly one verified payment for this order.",
            )

        payment = verified_payments[0]
        if (
            payment.amount != order.total_amount
            or payment.currency.upper() != order.currency.upper()
        ):
            raise HTTPException(
                409,
                "The verified payment does not match the order total and currency.",
            )

        try:
            wallet_account = await get_or_create_wallet_account(
                db,
                order.customer_id,
                order.currency,
            )
            wallet_transaction = await post_wallet_transaction(
                db,
                wallet_account_id=wallet_account.id,
                transaction_type=WalletTransactionType.REFUND,
                amount=order.total_amount,
                idempotency_key=f"order-refund:{order.id}",
                source_type="order_refund",
                source_id=order.id,
                note=f"Refund for order {order.order_number}",
                created_by=admin.id,
            )
            await enqueue_wallet_transaction_notification(
                db, wallet_transaction, "wallet_refunded"
            )
            order.status = OrderStatus.REFUNDED
            await db.commit()
        except Exception:
            await db.rollback()
            raise

        return await load_order(db, order.id)

    order.status = payload.status
    if (
        payload.status == OrderStatus.PROCESSING
        and previous_status != OrderStatus.PROCESSING
    ):
        await enqueue_order_public_activity(db, order, "order_confirmed")

    if (
        payload.status == OrderStatus.COMPLETED
        and previous_status != OrderStatus.COMPLETED
    ):
        order.completed_at = now_utc()
        await enqueue_public_activity(
            db,
            f"delivery_completed:{order.id}",
            "delivery_completed",
            order_number=order.order_number,
        )

    if payload.status == OrderStatus.CANCELLED:
        from app.services.inventory import release_order_inventory
        await release_order_inventory(db, order)
        await release_order_discount(db, order)
    if (
        payload.status == OrderStatus.COMPLETED
        and previous_status != OrderStatus.COMPLETED
    ):
        await qualify_referrals_for_completed_order(db, order)
        await qualify_milestone_rewards_for_completed_order(db, order)

    await db.commit()
    return await load_order(db, order.id)
