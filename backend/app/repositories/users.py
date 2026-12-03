from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import User


async def get_by_email(db: AsyncSession, email: str) -> User | None:
    stmt = select(User).where(func.lower(User.email) == email.strip().lower())
    return (await db.execute(stmt)).scalar_one_or_none()


async def get_by_id(db: AsyncSession, user_id: int) -> User | None:
    return await db.get(User, user_id)


async def upsert_user(db: AsyncSession, email: str, password_hash: str) -> User:
    user = await get_by_email(db, email)
    if user is None:
        user = User(email=email.strip().lower(), password_hash=password_hash, is_active=True)
        db.add(user)
    else:
        user.password_hash = password_hash
        user.is_active = True
    await db.flush()
    return user
