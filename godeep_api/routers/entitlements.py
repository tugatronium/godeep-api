"""Entitlement checks — replacement for Oculus Entitlements.IsUserEntitledToApplication."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_session
from ..models import Entitlement, User
from ..schemas import EntitlementCheckOut, EntitlementOut
from ..security import current_user

router = APIRouter(prefix="/entitlements", tags=["entitlements"])


def _active(row: Entitlement) -> bool:
    if row.expires_at is None:
        return True
    return row.expires_at > datetime.now(timezone.utc)


@router.get("/me", response_model=list[EntitlementOut])
async def list_my_entitlements(
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> list[EntitlementOut]:
    rows = (await session.execute(select(Entitlement).where(Entitlement.user_id == user.id))).scalars().all()
    return [
        EntitlementOut(sku=r.sku, granted_at=r.granted_at, expires_at=r.expires_at, active=_active(r))
        for r in rows
    ]


@router.get("/me/{sku}", response_model=EntitlementCheckOut)
async def check_entitlement(
    sku: str,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> EntitlementCheckOut:
    row = (await session.execute(
        select(Entitlement).where(Entitlement.user_id == user.id, Entitlement.sku == sku)
    )).scalar_one_or_none()
    return EntitlementCheckOut(user_id=user.id, sku=sku, entitled=row is not None and _active(row))
