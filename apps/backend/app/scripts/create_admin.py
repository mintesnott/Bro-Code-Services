import asyncio
import getpass
import sys

from sqlalchemy import select

from app.core.security import hash_password
from app.db.session import AsyncSessionLocal, engine
from app.models import AdminUser


async def main() -> None:
    email = input("Admin email: ").strip().lower()
    full_name = input("Full name: ").strip()
    password = getpass.getpass("Password (min 10 characters): ")
    if len(password) < 8:
        sys.exit("Password too short.")
    if password != getpass.getpass("Repeat password: "):
        sys.exit("Passwords do not match.")

    async with AsyncSessionLocal() as db:
        if await db.scalar(select(AdminUser).where(AdminUser.email == email)):
            sys.exit("An admin with that email already exists.")
        db.add(AdminUser(
            email=email,
            full_name=full_name,
            password_hash=hash_password(password),
            role="super_admin",
        ))
        await db.commit()
    await engine.dispose()
    print(f"Admin '{email}' created.")


if __name__ == "__main__":
    asyncio.run(main())