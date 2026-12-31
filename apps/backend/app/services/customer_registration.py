import hashlib

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Customer
from app.models.referral import ReferralInvite
from app.models.rewards import (
    CampaignType,
    Referral,
    ReferralStatus,
    RewardCampaign,
)
from app.schemas.order import CustomerUpsert
from app.services.orders import now_utc
from app.services.public_activity import enqueue_public_activity
from app.services.referrals import has_issued_referral_reward


async def register_customer(
    payload: CustomerUpsert,
    db: AsyncSession,
    reject_blocked: bool = False,
) -> Customer:
    customer = await db.scalar(
        select(Customer).where(Customer.telegram_id == payload.telegram_id)
    )
    is_new_customer = customer is None

    if is_new_customer:
        customer = Customer(
            telegram_id=payload.telegram_id,
            full_name=payload.full_name,
            telegram_username=payload.telegram_username,
            phone=payload.phone,
        )
        db.add(customer)
        try:
            await db.flush()
        except IntegrityError:
            await db.rollback()
            raise HTTPException(
                409,
                "Customer data conflicts with an existing record (phone or Telegram id).",
            ) from None
    else:
        if reject_blocked and customer.is_blocked:
            raise HTTPException(403, "Customer account is blocked")

        customer.full_name = payload.full_name
        customer.telegram_username = payload.telegram_username
        if payload.phone:
            customer.phone = payload.phone

    if is_new_customer and payload.referral_code:
        code_hash = hashlib.sha256(
            payload.referral_code.encode()
        ).hexdigest()

        invite = await db.scalar(
            select(ReferralInvite)
            .where(
                ReferralInvite.code_hash == code_hash,
                ReferralInvite.is_active.is_(True),
            )
            .with_for_update()
        )

        if invite is not None:
            campaign = await db.get(RewardCampaign, invite.campaign_id)
            referrer = await db.get(Customer, invite.referrer_customer_id)
            now = now_utc()

            referrer_already_rewarded = (
                referrer is not None
                and await has_issued_referral_reward(
                    db, campaign.id, invite.referrer_customer_id
                )
            ) if campaign is not None else False

            invite_valid = (
                referrer is not None
                and not referrer_already_rewarded
                and not referrer.is_blocked
                and campaign is not None
                and campaign.campaign_type == CampaignType.REFERRAL
                and campaign.is_active
                and campaign.starts_at <= now
                and (
                    campaign.ends_at is None
                    or campaign.ends_at > now
                )
                and (
                    invite.expires_at is None
                    or invite.expires_at > now
                )
                and invite.referrer_customer_id != customer.id
            )

            if invite_valid:
                db.add(
                    Referral(
                        campaign_id=campaign.id,
                        referrer_customer_id=invite.referrer_customer_id,
                        referred_customer_id=customer.id,
                        status=ReferralStatus.PENDING,
                    )
                )

    if is_new_customer:
        await enqueue_public_activity(
            db,
            f"customer_registered:{customer.id}",
            "customer_registered",
        )

    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            409,
            "Customer data conflicts with an existing record (phone or Telegram id).",
        )

    await db.refresh(customer)
    return customer
