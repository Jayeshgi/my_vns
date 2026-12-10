import logging
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User
from app.schemas.owner import ProfileCreate, ProfileUpdate
from app.services.exceptions import (
    EmailAlreadyInUse,
    ProfileAlreadyExists,
    ProfileIncomplete,
)

logger = logging.getLogger(__name__)


async def _email_taken(db: AsyncSession, email: str, user_id: UUID) -> bool:
    other = await db.scalar(
        select(User.user_id).where(User.email == email, User.user_id != user_id)
    )
    return other is not None


async def create_profile(
    db: AsyncSession,
    user: User,
    body: ProfileCreate,
) -> User:
    user = await db.get(
        User, user.user_id, with_for_update=True, populate_existing=True
    )
    if user.is_profile_complete:
        logger.warning("Create profile failed")
        raise ProfileAlreadyExists

    if user.email_verified and body.email != user.email:
        raise HTTPException(
            409, "Use your verified sign-in email to create your profile"
        )

    if await _email_taken(db, body.email, user.user_id):
        logger.warning("Create profile failed")
        raise EmailAlreadyInUse

    user.name = body.name
    user.email = body.email
    user.address = body.address
    user.city = body.city
    user.pincode = body.pincode
    user.is_profile_complete = True
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        logger.warning("Create profile failed")
        raise EmailAlreadyInUse from exc

    await db.refresh(user)
    return user


async def update_profile(
    db: AsyncSession,
    user: User,
    body: ProfileUpdate,
) -> User:
    user = await db.get(
        User, user.user_id, with_for_update=True, populate_existing=True
    )
    if not user.is_profile_complete:
        logger.warning("Update profile failed")
        raise ProfileIncomplete

    changes = body.model_dump(exclude_unset=True)

    if "email" in changes and await _email_taken(db, changes["email"], user.user_id):
        logger.warning("Update profile failed")
        raise EmailAlreadyInUse

    if "email" in changes and changes["email"] != user.email:
        if user.email_verified and not user.phone:
            raise HTTPException(409, "Contact support to change your sign-in email")
        user.email_verified = False
        user.password_hash = None

    for field, value in changes.items():
        setattr(user, field, value)

    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        if "email" not in changes:
            raise
        logger.warning("Update profile failed")
        raise EmailAlreadyInUse from exc

    await db.refresh(user)
    return user
