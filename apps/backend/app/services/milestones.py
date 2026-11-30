from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Customer, Order
from app.models.order import OrderStatus
from app.models.rewards import CampaignType, RewardCampaign, RewardClaim
from app.services.reward_allocation import allocate_automatic_reward


async def qualify_milestone_rewards_for_completed_order(
    db: AsyncSession,
    order: Order,
) -> int:
    """Allocate milestone rewards to eligible customers in FCFS order.

    The caller invokes this after an order transitions to COMPLETED and owns
    the transaction commit. Campaign row locks serialize reward allocation.

    A customer's qualifying order is their Nth completed order in the
    campaign's date window and currency, where N is minimum_paid_orders.
    """
    if order.status != OrderStatus.COMPLETED or order.completed_at is None:
        return 0

    # Include all active campaigns so a later completion can retry customers
    # who qualified earlier but could not receive a reward (for example,
    # because the campaign temporarily lacked sufficient budget).
    campaign_ids = (
        await db.scalars(
            select(RewardCampaign.id)
            .where(
                RewardCampaign.campaign_type == CampaignType.MILESTONE,
                RewardCampaign.is_active.is_(True),
            )
            .order_by(RewardCampaign.id)
        )
    ).all()

    rewards_issued = 0

    for campaign_id in campaign_ids:
        campaign = await db.scalar(
            select(RewardCampaign)
            .where(RewardCampaign.id == campaign_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if campaign is None or not campaign.is_active:
            continue

        threshold = campaign.minimum_paid_orders
        if threshold < 1 or campaign.max_winners is None:
            continue

        order_filters = [
            Order.status == OrderStatus.COMPLETED,
            Order.completed_at.is_not(None),
            Order.completed_at >= campaign.starts_at,
            Order.currency == campaign.currency,
            Customer.is_blocked.is_(False),
        ]
        if campaign.ends_at is not None:
            order_filters.append(Order.completed_at < campaign.ends_at)

        # Rank each customer's completed orders within the campaign window.
        ranked_orders = (
            select(
                Order.customer_id.label("customer_id"),
                Order.id.label("order_id"),
                Order.completed_at.label("completed_at"),
                func.row_number()
                .over(
                    partition_by=Order.customer_id,
                    order_by=(Order.completed_at, Order.id),
                )
                .label("completion_rank"),
            )
            .join(Customer, Customer.id == Order.customer_id)
            .where(*order_filters)
            .subquery()
        )

        already_claimed = (
            select(RewardClaim.id)
            .where(
                RewardClaim.campaign_id == campaign.id,
                RewardClaim.customer_id == ranked_orders.c.customer_id,
            )
            .exists()
        )
        order_already_used = (
            select(RewardClaim.id)
            .where(RewardClaim.order_id == ranked_orders.c.order_id)
            .exists()
        )

        eligible_customers = (
            await db.execute(
                select(
                    ranked_orders.c.customer_id,
                    ranked_orders.c.order_id,
                    ranked_orders.c.completed_at,
                )
                .where(
                    ranked_orders.c.completion_rank == threshold,
                    ~already_claimed,
                    ~order_already_used,
                )
                .order_by(
                    ranked_orders.c.completed_at,
                    ranked_orders.c.customer_id,
                )
            )
        ).all()

        for (
            customer_id,
            qualifying_order_id,
            qualifying_completed_at,
        ) in eligible_customers:
            if not campaign.is_active:
                break

            available_budget = (
                campaign.budget_limit - campaign.reserved_budget - campaign.spent_budget
            )
            if campaign.reward_cost > available_budget:
                # Leave the campaign active; a later completion can retry
                # eligible customers in the same FCFS order.
                break

            await allocate_automatic_reward(
                db,
                campaign_id=campaign.id,
                customer_id=customer_id,
                order_id=qualifying_order_id,
                now=qualifying_completed_at,
            )
            rewards_issued += 1

    return rewards_issued
