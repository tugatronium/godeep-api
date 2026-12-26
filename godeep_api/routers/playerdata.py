"""Player save blob, inventory, stats, settings — one row per user, atomic patches."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_session
from ..models import PlayerData, User
from ..schemas import PlayerDataOut, PlayerDataPatchIn
from ..security import current_user

router = APIRouter(prefix="/playerdata", tags=["playerdata"])


async def _get_or_create(session: AsyncSession, user_id: int) -> PlayerData:
    row = await session.get(PlayerData, user_id)
    if row is None:
        row = PlayerData(user_id=user_id, save_blob={}, inventory={}, stats={}, settings={})
        session.add(row)
        await session.flush()
    return row


@router.get("/me", response_model=PlayerDataOut)
async def get_mine(
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> PlayerDataOut:
    row = await _get_or_create(session, user.id)
    return PlayerDataOut(
        user_id=row.user_id, version=row.version, save_blob=row.save_blob,
        inventory=row.inventory, stats=row.stats, settings=row.settings,
        updated_at=row.updated_at,
    )


@router.patch("/me", response_model=PlayerDataOut)
async def patch_mine(
    body: PlayerDataPatchIn,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> PlayerDataOut:
    row = await _get_or_create(session, user.id)
    if body.expected_version is not None and body.expected_version != row.version:
        raise HTTPException(status.HTTP_409_CONFLICT, f"version is {row.version}, not {body.expected_version}")
    if body.save_blob is not None:
        row.save_blob = body.save_blob
    if body.inventory is not None:
        row.inventory = body.inventory
    if body.stats is not None:
        row.stats = body.stats
    if body.settings is not None:
        row.settings = body.settings
    row.version += 1
    await session.flush()
    return PlayerDataOut(
        user_id=row.user_id, version=row.version, save_blob=row.save_blob,
        inventory=row.inventory, stats=row.stats, settings=row.settings,
        updated_at=row.updated_at,
    )
