from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import decode_access_token
from app.db.session import get_db
from app.models.user import User

bearer = HTTPBearer()


async def get_current_user(
    creds: HTTPAuthorizationCredentials = Depends(bearer),
    db: AsyncSession = Depends(get_db),
) -> User:
    identity = decode_access_token(creds.credentials)
    if identity is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token")
    user_id, version = identity
    user = await db.scalar(
        select(User).where(User.user_id == user_id, User.session_version == version)
    )
    if not user:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "Your session ended. Sign in again."
        )
    return user


async def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.user_id not in settings.admin_user_ids:
        raise HTTPException(403, "Administrator access required")
    return user
