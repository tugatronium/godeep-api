"""Auth endpoints: username/password + Oculus-style nonce exchange.

The Oculus login path mirrors Users.GetLoggedInUser + Entitlements.IsUserEntitledToApplication:
the game ships the Oculus ID and a fresh nonce, the server trusts it (in a real deployment the
server would verify the nonce against Meta's Graph API), and either creates or looks up the
account, then issues a JWT.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_session
from ..models import Entitlement, User
from ..schemas import LoginIn, OculusLoginIn, RegisterIn, TokenOut, UserOut
from ..security import current_user, hash_password, issue_token, verify_password

router = APIRouter(prefix="/auth", tags=["auth"])


async def _grant_base_entitlement(session: AsyncSession, user_id: int) -> None:
    exists = await session.execute(
        select(Entitlement).where(Entitlement.user_id == user_id, Entitlement.sku == "game")
    )
    if exists.scalar_one_or_none() is None:
        session.add(Entitlement(user_id=user_id, sku="game"))


@router.post("/register", response_model=TokenOut)
async def register(body: RegisterIn, session: AsyncSession = Depends(get_session)) -> TokenOut:
    user = User(
        username=body.username,
        display_name=body.display_name or body.username,
        password_hash=hash_password(body.password),
    )
    session.add(user)
    try:
        await session.flush()
    except IntegrityError:
        raise HTTPException(status.HTTP_409_CONFLICT, "username taken")

    await _grant_base_entitlement(session, user.id)
    token, exp = await issue_token(session, user.id)
    return TokenOut(access_token=token, expires_at=exp, user_id=user.id)


@router.post("/login", response_model=TokenOut)
async def login(body: LoginIn, session: AsyncSession = Depends(get_session)) -> TokenOut:
    row = (await session.execute(select(User).where(User.username == body.username))).scalar_one_or_none()
    if row is None or not row.password_hash or not verify_password(body.password, row.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid credentials")
    if row.banned:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "banned")
    token, exp = await issue_token(session, row.id)
    return TokenOut(access_token=token, expires_at=exp, user_id=row.id)


@router.post("/oculus", response_model=TokenOut)
async def oculus_login(body: OculusLoginIn, session: AsyncSession = Depends(get_session)) -> TokenOut:
    # In a production replacement we'd verify body.oculus_nonce with Meta's Graph API:
    # POST https://graph.oculus.com/user_nonce_validate access_token=<app_token>&nonce=<nonce>&user_id=<oculus_id>
    # For the mock we trust it.
    row = (await session.execute(select(User).where(User.oculus_id == body.oculus_id))).scalar_one_or_none()
    if row is None:
        row = User(
            oculus_id=body.oculus_id,
            username=f"oc_{body.oculus_id}"[:32],
            display_name=body.display_name,
        )
        session.add(row)
        try:
            await session.flush()
        except IntegrityError:
            # Race on unique username — append a suffix.
            row.username = f"oc_{body.oculus_id[-6:]}_{row.id or 0}"[:32]
            await session.flush()
    elif row.banned:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "banned")

    await _grant_base_entitlement(session, row.id)
    token, exp = await issue_token(session, row.id)
    return TokenOut(access_token=token, expires_at=exp, user_id=row.id)


@router.get("/me", response_model=UserOut)
async def me(user: User = Depends(current_user)) -> UserOut:
    return UserOut.model_validate(user)
