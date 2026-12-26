"""JWT issuing, verification, and dependency for protected endpoints."""
from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException, Request, status
from jose import JWTError, jwt
from passlib.context import CryptContext
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from .config import settings
from .db import get_session
from .models import Session as SessionRow, User

pwd_ctx = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(pw: str) -> str:
    return pwd_ctx.hash(pw)


def verify_password(pw: str, h: str) -> bool:
    return pwd_ctx.verify(pw, h)


async def issue_token(session: AsyncSession, user_id: int) -> tuple[str, datetime]:
    jti = secrets.token_urlsafe(24)
    now = datetime.now(timezone.utc)
    exp = now + timedelta(seconds=settings.token_ttl_seconds)
    claims = {"sub": str(user_id), "jti": jti, "iat": int(now.timestamp()), "exp": int(exp.timestamp())}
    token = jwt.encode(claims, settings.jwt_secret, algorithm=settings.jwt_alg)
    session.add(SessionRow(id=jti, user_id=user_id, expires_at=exp))
    return token, exp


async def _decode(token: str) -> dict:
    try:
        return jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_alg])
    except JWTError as e:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, f"invalid token: {e}")


async def current_user(
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> User:
    auth = request.headers.get("authorization", "")
    if not auth.lower().startswith("bearer "):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "missing bearer token")
    token = auth[7:].strip()
    claims = await _decode(token)
    jti = claims.get("jti")
    sub = claims.get("sub")
    if not jti or not sub:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "malformed token")

    row = (await session.execute(select(SessionRow).where(SessionRow.id == jti))).scalar_one_or_none()
    if row is None or row.revoked:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "token revoked")

    user = (await session.execute(select(User).where(User.id == int(sub)))).scalar_one_or_none()
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "user missing")
    if user.banned:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "banned")
    return user
