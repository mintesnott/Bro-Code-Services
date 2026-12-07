import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import String, cast, func, or_, select
from sqlalchemy.orm import selectinload

from app.api.deps import CurrentAdmin, DbSession, require_permission
from app.core.permissions import Permission, has_permission
from app.models import (
    BankTransaction,
    BankTransactionStatus,
    Customer,
    DeviceMessage,
    MessageStatus,
    Order,
    OrderAssignment,
    Payment,
    PaymentStatus,
    ReceivingAccount,
    WalletAccount,
    WalletDeposit,
    WalletDepositStatus,
)
from app.schemas.payment import (
    ApproveIn,
    BankTransactionOut,
    DeviceMessageOut,
    PaymentAdminListOut,
    PaymentAdminOut,
    ReasonIn,
)
from app.schemas.wallet import (
    WalletCustomerBalanceOut,
    WalletCustomerBalancePageOut,
    WalletDepositAdminOut,
    WalletDepositApproveIn,
    WalletDepositOut,
    WalletDepositRejectIn,
    WalletReceivingAccountSummary,
    WalletSummaryOut,
)
from app.services.orders import lock_row
from app.services.payments import approve_payment, match_payment, reject_payment
from app.services.wallet_admin import approve_wallet_deposit, reject_wallet_deposit

router = APIRouter(
    prefix="/admin",
    tags=["admin: payment verification"],
    dependencies=[Depends(require_permission(Permission.PAYMENTS_REVIEW))],
)


async def _ensure_payment_access(
    db: DbSession,
    admin: CurrentAdmin,
    payment_id: uuid.UUID,
) -> None:
    if admin.role == "super_admin":
        return

    if admin.role != "admin":
        raise HTTPException(404, "Payment not found")

    payment_order_id = await db.scalar(
        select(Payment.order_id).where(Payment.id == payment_id)
    )
    if payment_order_id is None:
        raise HTTPException(404, "Payment not found")

    assigned_admin_id = await db.scalar(
        select(OrderAssignment.assigned_admin_telegram_id).where(
            OrderAssignment.order_id == payment_order_id
        )
    )

    # Unassigned payments can be reviewed by any Admin with this route's permission.
    if assigned_admin_id is None:
        return

    if assigned_admin_id != admin.telegram_id:
        raise HTTPException(404, "Payment not found")


@router.get("/payments", response_model=list[PaymentAdminListOut])
async def list_payments(
    db: DbSession,
    admin: CurrentAdmin,
    status: PaymentStatus | None = None,
    limit: int = 50,
    offset: int = 0,
):
    stmt = (
        select(Payment)
        .options(selectinload(Payment.order).selectinload(Order.customer))
        .order_by(Payment.created_at.desc())
    )

    if admin.role == "admin":
        stmt = stmt.outerjoin(
            OrderAssignment, OrderAssignment.order_id == Payment.order_id
        ).where(
            or_(
                OrderAssignment.order_id.is_(None),
                OrderAssignment.assigned_admin_telegram_id == admin.telegram_id,
            )
        )

    if status:
        stmt = stmt.where(Payment.status == status)

    payments = (
        await db.scalars(stmt.limit(min(limit, 200)).offset(offset))
    ).all()

    return [
        PaymentAdminListOut(
            **PaymentAdminOut.model_validate(payment).model_dump(),
            order_number=payment.order.order_number,
            customer=payment.order.customer,
        )
        for payment in payments
    ]


@router.get("/wallet-deposits", response_model=list[WalletDepositAdminOut])
async def list_wallet_deposits(
    db: DbSession,
    admin: CurrentAdmin,
    status: WalletDepositStatus | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
):
    """List wallet funding claims for admins with payment-review permission."""
    stmt = (
        select(WalletDeposit, Customer, ReceivingAccount.label)
        .join(Customer, Customer.id == WalletDeposit.customer_id)
        .outerjoin(
            ReceivingAccount,
            ReceivingAccount.id == WalletDeposit.receiving_account_id,
        )
        .order_by(WalletDeposit.created_at.desc())
    )
    if status is not None:
        stmt = stmt.where(WalletDeposit.status == status)

    rows = (await db.execute(stmt.limit(limit).offset(offset))).all()
    return [
        WalletDepositAdminOut(
            **WalletDepositOut.model_validate(deposit).model_dump(),
            customer_id=customer.id,
            customer_full_name=customer.full_name,
            customer_telegram_id=customer.telegram_id,
            customer_telegram_username=customer.telegram_username,
            customer_phone=customer.phone,
            receiving_account_label=account_label,
            admin_note=deposit.admin_note,
            reviewed_by=deposit.reviewed_by,
            reviewed_at=deposit.reviewed_at,
        )
        for deposit, customer, account_label in rows
    ]


@router.get("/wallet-summary", response_model=WalletSummaryOut)
async def get_wallet_summary(db: DbSession, admin: CurrentAdmin):
    """Return customer wallet liability separately from verified bank receipts."""
    etb_accounts = WalletAccount.currency == "ETB"
    total_liability = await db.scalar(
        select(func.coalesce(func.sum(WalletAccount.balance), 0)).where(etb_accounts)
    )
    positive_customers = await db.scalar(
        select(func.count(func.distinct(WalletAccount.customer_id))).where(
            etb_accounts,
            WalletAccount.balance > 0,
        )
    )
    wallet_customers = await db.scalar(
        select(func.count(func.distinct(WalletAccount.customer_id))).where(etb_accounts)
    )

    verified_wallet_receipts = (
        BankTransaction.wallet_deposit_id.is_not(None),
        BankTransaction.status == BankTransactionStatus.MATCHED,
        BankTransaction.currency == "ETB",
        WalletDeposit.status == WalletDepositStatus.VERIFIED,
    )
    receipt_total = await db.scalar(
        select(func.coalesce(func.sum(BankTransaction.amount), 0))
        .join(WalletDeposit, WalletDeposit.id == BankTransaction.wallet_deposit_id)
        .where(*verified_wallet_receipts)
    )

    effective_receiving_account_id = func.coalesce(
        BankTransaction.receiving_account_id,
        WalletDeposit.receiving_account_id,
    )
    account_rows = (
        await db.execute(
            select(
                effective_receiving_account_id,
                ReceivingAccount.label,
                func.coalesce(func.sum(BankTransaction.amount), 0),
                func.count(BankTransaction.id),
            )
            .join(
                WalletDeposit,
                WalletDeposit.id == BankTransaction.wallet_deposit_id,
            )
            .outerjoin(
                ReceivingAccount,
                ReceivingAccount.id == effective_receiving_account_id,
            )
            .where(*verified_wallet_receipts)
            .group_by(effective_receiving_account_id, ReceivingAccount.label)
            .order_by(ReceivingAccount.label)
        )
    ).all()

    return WalletSummaryOut(
        total_customer_liability=total_liability or 0,
        customers_with_positive_balance=positive_customers or 0,
        total_verified_incoming_funds=receipt_total or 0,
        total_wallet_customers=wallet_customers or 0,
        receiving_accounts=[
            WalletReceivingAccountSummary(
                receiving_account_id=account_id,
                receiving_account_label=label or "Unassigned",
                verified_amount=amount,
                transaction_count=count,
            )
            for account_id, label, amount, count in account_rows
        ],
    )


@router.get(
    "/wallet-customers",
    response_model=WalletCustomerBalancePageOut,
)
async def list_wallet_customers(
    db: DbSession,
    admin: CurrentAdmin,
    search: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
):
    """Search and paginate customer wallet balances."""
    stmt = (
        select(WalletAccount, Customer)
        .join(Customer, Customer.id == WalletAccount.customer_id)
        .where(WalletAccount.currency == "ETB")
    )

    if search and search.strip():
        term = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Customer.full_name.ilike(term),
                cast(Customer.telegram_id, String).ilike(term),
                Customer.telegram_username.ilike(term),
                Customer.phone.ilike(term),
            )
        )

    count_stmt = select(func.count()).select_from(stmt.order_by(None).subquery())
    total = await db.scalar(count_stmt) or 0

    rows = (
        await db.execute(
            stmt.order_by(WalletAccount.balance.desc(), Customer.full_name)
            .limit(limit)
            .offset(offset)
        )
    ).all()

    return WalletCustomerBalancePageOut(
        items=[
            WalletCustomerBalanceOut(
                wallet_account_id=account.id,
                customer_id=customer.id,
                customer_full_name=customer.full_name,
                customer_telegram_id=customer.telegram_id,
                customer_telegram_username=customer.telegram_username,
                customer_phone=customer.phone,
                balance=account.balance,
                currency=account.currency,
            )
            for account, customer in rows
        ],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/wallet-deposits/{deposit_id}/approve",
    response_model=WalletDepositAdminOut,
)
async def approve_wallet_deposit_route(
    deposit_id: uuid.UUID,
    payload: WalletDepositApproveIn,
    admin: CurrentAdmin,
    db: DbSession,
):
    deposit = await approve_wallet_deposit(
        db,
        deposit_id,
        admin,
        payload.bank_transaction_id,
        payload.note,
        can_override=has_permission(admin.role, Permission.PAYMENTS_OVERRIDE),
    )
    customer = await db.get(Customer, deposit.customer_id)
    return WalletDepositAdminOut(
        **WalletDepositOut.model_validate(deposit).model_dump(),
        customer_id=customer.id,
        customer_full_name=customer.full_name,
        customer_telegram_id=customer.telegram_id,
        customer_telegram_username=customer.telegram_username,
        customer_phone=customer.phone,
        receiving_account_label=(
            await db.scalar(
                select(ReceivingAccount.label).where(
                    ReceivingAccount.id == deposit.receiving_account_id
                )
            )
            if deposit.receiving_account_id
            else None
        ),
        admin_note=deposit.admin_note,
        reviewed_by=deposit.reviewed_by,
        reviewed_at=deposit.reviewed_at,
    )


@router.post(
    "/wallet-deposits/{deposit_id}/reject",
    response_model=WalletDepositAdminOut,
)
async def reject_wallet_deposit_route(
    deposit_id: uuid.UUID,
    payload: WalletDepositRejectIn,
    admin: CurrentAdmin,
    db: DbSession,
):
    deposit = await reject_wallet_deposit(db, deposit_id, admin, payload.reason)
    customer = await db.get(Customer, deposit.customer_id)
    return WalletDepositAdminOut(
        **WalletDepositOut.model_validate(deposit).model_dump(),
        customer_id=customer.id,
        customer_full_name=customer.full_name,
        customer_telegram_id=customer.telegram_id,
        customer_telegram_username=customer.telegram_username,
        customer_phone=customer.phone,
        receiving_account_label=(
            await db.scalar(
                select(ReceivingAccount.label).where(
                    ReceivingAccount.id == deposit.receiving_account_id
                )
            )
            if deposit.receiving_account_id
            else None
        ),
        admin_note=deposit.admin_note,
        reviewed_by=deposit.reviewed_by,
        reviewed_at=deposit.reviewed_at,
    )


@router.get("/bank-transactions", response_model=list[BankTransactionOut])
async def list_bank_transactions(
    db: DbSession,
    admin: CurrentAdmin,
    status: BankTransactionStatus | None = None,
    limit: int = 50,
    offset: int = 0,
):
    stmt = select(BankTransaction).order_by(BankTransaction.received_at.desc())

    if admin.role == "admin":
        stmt = (
            stmt.outerjoin(Payment, BankTransaction.payment_id == Payment.id)
            .outerjoin(
                OrderAssignment, OrderAssignment.order_id == Payment.order_id
            )
            .where(
                or_(
                    BankTransaction.payment_id.is_(None),
                    OrderAssignment.order_id.is_(None),
                    OrderAssignment.assigned_admin_telegram_id == admin.telegram_id,
                )
            )
        )

    if status:
        stmt = stmt.where(BankTransaction.status == status)

    return (await db.scalars(stmt.limit(min(limit, 200)).offset(offset))).all()


@router.get("/device-messages", response_model=list[DeviceMessageOut])
async def list_device_messages(
    db: DbSession,
    admin: CurrentAdmin,
    status: MessageStatus | None = None,
    pending_only: bool = False,
    limit: int = 50,
    offset: int = 0,
):
    """Global device-message diagnostics are restricted to Super Admins."""
    if admin.role != "super_admin":
        raise HTTPException(403, "Only Super Admins can view global device messages")

    stmt = select(DeviceMessage).order_by(DeviceMessage.received_at.desc())
    if status:
        stmt = stmt.where(DeviceMessage.status == status)
    if pending_only:
        stmt = stmt.where(DeviceMessage.reviewed_at.is_(None))

    return (await db.scalars(stmt.limit(min(limit, 200)).offset(offset))).all()


@router.post("/device-messages/{message_id}/review", response_model=DeviceMessageOut)
async def mark_device_message_reviewed(
    message_id: uuid.UUID,
    db: DbSession,
    admin: CurrentAdmin,
):
    """Mark one outgoing debit notification as reviewed, retaining its audit record."""
    if admin.role != "super_admin":
        raise HTTPException(403, "Only Super Admins can mark device messages reviewed")

    message = await lock_row(db, DeviceMessage, message_id)
    if message is None:
        raise HTTPException(404, "Device message not found")
    if message.status != MessageStatus.OUTGOING_REVIEW:
        raise HTTPException(409, "Only outgoing review messages can be marked reviewed")
    if message.reviewed_at is not None:
        raise HTTPException(409, "Device message has already been reviewed")

    message.reviewed_by = admin.id
    message.reviewed_at = datetime.now(UTC)
    await db.commit()
    await db.refresh(message)
    return message


@router.post("/payments/{payment_id}/rematch", response_model=PaymentAdminOut)
async def rematch(
    payment_id: uuid.UUID,
    admin: CurrentAdmin,
    db: DbSession,
):
    """Re-run matching only for a payment the current admin may access."""
    await _ensure_payment_access(db, admin, payment_id)
    await match_payment(db, payment_id)
    await db.commit()

    payment = await db.get(Payment, payment_id)
    if payment is None:
        raise HTTPException(404, "Payment not found")
    await db.refresh(payment)
    return payment


@router.post("/payments/{payment_id}/approve", response_model=PaymentAdminOut)
async def approve(
    payment_id: uuid.UUID,
    payload: ApproveIn,
    admin: CurrentAdmin,
    db: DbSession,
):
    await _ensure_payment_access(db, admin, payment_id)

    return await approve_payment(
        db,
        payment_id,
        admin,
        payload.bank_transaction_id,
        payload.note,
        can_override=has_permission(admin.role, Permission.PAYMENTS_OVERRIDE),
    )


@router.post("/payments/{payment_id}/reject", response_model=PaymentAdminOut)
async def reject(
    payment_id: uuid.UUID,
    payload: ReasonIn,
    admin: CurrentAdmin,
    db: DbSession,
):
    await _ensure_payment_access(db, admin, payment_id)
    return await reject_payment(db, payment_id, admin, payload.reason)


@router.post("/bank-transactions/{tx_id}/ignore")
async def ignore_transaction(
    tx_id: uuid.UUID,
    payload: ReasonIn,
    admin: CurrentAdmin,
    db: DbSession,
):
    if admin.role != "super_admin":
        raise HTTPException(403, "Only Super Admins can delete unmatched bank transactions")

    tx = await lock_row(db, BankTransaction, tx_id)
    if tx is None:
        raise HTTPException(404, "Bank transaction not found")

    if tx.status != BankTransactionStatus.UNMATCHED:
        raise HTTPException(
            409,
            f"Only unmatched transactions can be deleted (this one is {tx.status.value})",
        )

    if tx.payment_id is not None:
        raise HTTPException(
            409,
            "A transaction linked to a payment cannot be deleted",
        )

    await db.delete(tx)
    await db.commit()
    return {"message": "Bank transaction permanently deleted"}
