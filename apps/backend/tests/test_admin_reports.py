from datetime import datetime, timezone

from sqlalchemy import update

from app.models import Customer, Order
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

    inside_period = datetime(2026, 1, 15, 12, 0, tzinfo=timezone.utc)
    outside_period = datetime(2026, 1, 5, 12, 0, tzinfo=timezone.utc)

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
