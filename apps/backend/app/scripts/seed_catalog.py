import asyncio
from decimal import Decimal

from sqlalchemy import select

from app.db.session import AsyncSessionLocal, engine
from app.models import Category, Product

PHONE = [{"key": "phone_number", "label": "Phone number", "required": True}]
TG_USER = [{"key": "telegram_username", "label": "Telegram username", "required": True}]


async def main() -> None:
    async with AsyncSessionLocal() as db:
        exists = await db.scalar(select(Category).where(Category.slug == "ethio-telecom"))
        if exists:
            print("Seed data already present, nothing to do.")
            return

        telecom = Category(name="Ethio Telecom", slug="ethio-telecom")
        limited = Category(name="Limited", slug="ethio-telecom-limited", parent=telecom)
        daily = Category(name="Daily", slug="ethio-telecom-limited-daily", parent=limited)
        premium = Category(name="Telegram Premium", slug="telegram-premium")

        db.add_all([telecom, limited, daily, premium])
        db.add_all([
            Product(category=daily, name="5 Birr Daily", price=Decimal(5),
                    details={"validity": "24 hours"}, input_fields=PHONE),
            Product(category=daily, name="10 Birr Daily", price=Decimal(10),
                    details={"validity": "24 hours"}, input_fields=PHONE),
            Product(category=premium, name="1 Month", price=Decimal(700), input_fields=TG_USER),
            Product(category=premium, name="3 Months", price=Decimal(2000), input_fields=TG_USER),
        ])
        await db.commit()
        print("Seeded.")

    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())