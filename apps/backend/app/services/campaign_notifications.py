from datetime import UTC, datetime

from sqlalchemy import select, update

from app.models.campaign_notification import (
    CampaignNotificationEvent,
    CampaignNotificationOutbox,
)
from app.models.catalog import Product
from app.models.customer import Customer
from app.models.rewards import CampaignType, RewardCampaign


async def create_campaign_activation_notification(db, campaign: RewardCampaign) -> None:
    """Queue one announcement for every registered, unblocked Telegram customer."""
    if campaign.campaign_type == CampaignType.PERSONAL_GIFT:
        return

    now = datetime.now(UTC)
    scheduled_for = max(campaign.starts_at, now)

    reward_product_name = None
    if campaign.reward_product_id is not None:
        reward_product_name = await db.scalar(
            select(Product.name).where(Product.id == campaign.reward_product_id)
        )

    eligible_products = [
        {"id": str(product.id), "name": product.name}
        for product in campaign.eligible_products
    ]
    eligible_services = [
        {"id": str(service.id), "name": service.name}
        for service in campaign.eligible_services
    ]

    snapshot = {
        "campaign_id": str(campaign.id),
        "name": campaign.name,
        "description": campaign.description,
        "campaign_type": campaign.campaign_type.value,
        "reward_type": campaign.reward_type.value,
        "reward_value": str(campaign.reward_value),
        "reward_cost": str(campaign.reward_cost),
        "currency": campaign.currency,
        "reward_quantity": campaign.reward_quantity,
        "reward_product_name": reward_product_name,
        "minimum_purchase_amount": (
            str(campaign.minimum_purchase_amount)
            if campaign.minimum_purchase_amount is not None else None
        ),
        "max_discount_amount": (
            str(campaign.max_discount_amount)
            if campaign.max_discount_amount is not None else None
        ),
        "minimum_paid_orders": campaign.minimum_paid_orders,
        "referrals_required": campaign.referrals_required,
        "minimum_qualifying_order_amount": (
            str(campaign.minimum_qualifying_order_amount)
            if campaign.minimum_qualifying_order_amount is not None else None
        ),
        "minimum_service_amount": (
            str(campaign.minimum_service_amount)
            if campaign.minimum_service_amount is not None else None
        ),
        "eligible_products": eligible_products,
        "eligible_services": eligible_services,
        "max_claims": campaign.max_claims,
        "max_winners": campaign.max_winners,
        "starts_at": campaign.starts_at.isoformat(),
        "ends_at": campaign.ends_at.isoformat() if campaign.ends_at else None,
    }

    event = CampaignNotificationEvent(
        campaign_id=campaign.id,
        event_type="activated",
        campaign_snapshot=snapshot,
        scheduled_for=scheduled_for,
    )
    db.add(event)
    await db.flush()

    recipients = (
        await db.execute(
            select(Customer.id, Customer.telegram_id).where(
                Customer.is_blocked.is_(False),
                Customer.telegram_id.is_not(None),
            )
        )
    ).all()

    db.add_all(
        CampaignNotificationOutbox(
            event_id=event.id,
            customer_id=customer_id,
            recipient_telegram_id=telegram_id,
            next_attempt_at=scheduled_for,
        )
        for customer_id, telegram_id in recipients
    )


async def cancel_pending_campaign_notifications(db, campaign_id) -> None:
    """Cancel unsent announcements when a campaign is deactivated."""
    event_ids = select(CampaignNotificationEvent.id).where(
        CampaignNotificationEvent.campaign_id == campaign_id
    )
    await db.execute(
        update(CampaignNotificationOutbox)
        .where(
            CampaignNotificationOutbox.event_id.in_(event_ids),
            CampaignNotificationOutbox.status == "pending",
        )
        .values(
            status="cancelled",
            locked_until=None,
            lease_token=None,
            last_error="Campaign deactivated",
        )
    )
