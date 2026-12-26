"""Lobbies & matchmaking — Photon Fusion replacement surface.

Not wire-compatible with Photon's binary protocol. Models the lifecycle:
  create → list/discover → join (returns a photon_room_name + join token) → heartbeat → leave/close.

The heartbeat column lets a Fusion-Dedicated-Server adapter clean up abandoned lobbies.
"""
from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_session
from ..models import Lobby, LobbyMember, User
from ..schemas import (
    LobbyCreateIn, LobbyJoinOut, LobbyListOut, LobbyOut, MatchmakeIn,
)
from ..security import current_user

router = APIRouter(prefix="/lobbies", tags=["lobbies"])

_HEARTBEAT_STALE_SECONDS = 90


def _lobby_id() -> str:
    return secrets.token_urlsafe(16)[:22]


def _photon_room() -> str:
    return f"gd-{secrets.token_urlsafe(8)[:10]}"


def _photon_token(lobby_id: str, user_id: int) -> str:
    # Opaque token; a real Fusion backend would sign a short-lived auth blob.
    return secrets.token_urlsafe(24)


async def _lobby_player_count(session: AsyncSession, lobby_id: str) -> int:
    return (await session.execute(
        select(func.count()).select_from(LobbyMember).where(LobbyMember.lobby_id == lobby_id)
    )).scalar_one()


async def _to_out(session: AsyncSession, lobby: Lobby) -> LobbyOut:
    count = await _lobby_player_count(session, lobby.id)
    return LobbyOut(
        id=lobby.id, name=lobby.name, mode=lobby.mode, region=lobby.region, scene=lobby.scene,
        max_players=lobby.max_players, player_count=count, host_user_id=lobby.host_user_id,
        properties=lobby.properties, created_at=lobby.created_at,
        photon_room_name=lobby.photon_room_name,
        joinable=(not lobby.closed and count < lobby.max_players),
    )


@router.post("/", response_model=LobbyJoinOut, status_code=status.HTTP_201_CREATED)
async def create_lobby(
    body: LobbyCreateIn,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> LobbyJoinOut:
    lid = _lobby_id()
    room = _photon_room()
    tok = _photon_token(lid, user.id)
    lobby = Lobby(
        id=lid, name=body.name, mode=body.mode, region=body.region, scene=body.scene,
        max_players=body.max_players, host_user_id=user.id, properties=body.properties,
        photon_room_name=room, photon_token=tok,
    )
    session.add(lobby)
    session.add(LobbyMember(lobby_id=lid, user_id=user.id))
    await session.flush()
    return LobbyJoinOut(
        lobby=await _to_out(session, lobby),
        photon_room_name=room,
        photon_token=tok,
        user_id=user.id,
    )


@router.get("/", response_model=LobbyListOut)
async def list_lobbies(
    region: str = Query("us"),
    scene: str | None = None,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> LobbyListOut:
    _ = user
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=_HEARTBEAT_STALE_SECONDS)
    q = select(Lobby).where(
        Lobby.region == region,
        Lobby.closed.is_(False),
        Lobby.mode.in_(("public", "invite")),
        Lobby.last_heartbeat >= cutoff,
    )
    if scene is not None:
        q = q.where(Lobby.scene == scene)
    rows = (await session.execute(q.order_by(Lobby.created_at.desc()).limit(200))).scalars().all()
    outs = [await _to_out(session, r) for r in rows]
    return LobbyListOut(region=region, lobbies=outs, total=len(outs))


@router.post("/{lobby_id}/join", response_model=LobbyJoinOut)
async def join_lobby(
    lobby_id: str,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> LobbyJoinOut:
    lobby = await session.get(Lobby, lobby_id)
    if lobby is None or lobby.closed:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "lobby gone")
    count = await _lobby_player_count(session, lobby.id)
    if count >= lobby.max_players:
        raise HTTPException(status.HTTP_409_CONFLICT, "lobby full")

    already = (await session.execute(
        select(LobbyMember).where(and_(LobbyMember.lobby_id == lobby_id, LobbyMember.user_id == user.id))
    )).scalar_one_or_none()
    if already is None:
        session.add(LobbyMember(lobby_id=lobby_id, user_id=user.id))
        await session.flush()

    tok = _photon_token(lobby_id, user.id)
    return LobbyJoinOut(
        lobby=await _to_out(session, lobby),
        photon_room_name=lobby.photon_room_name,
        photon_token=tok,
        user_id=user.id,
    )


@router.post("/{lobby_id}/leave", status_code=status.HTTP_204_NO_CONTENT)
async def leave_lobby(
    lobby_id: str,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> None:
    member = (await session.execute(
        select(LobbyMember).where(and_(LobbyMember.lobby_id == lobby_id, LobbyMember.user_id == user.id))
    )).scalar_one_or_none()
    if member is not None:
        await session.delete(member)
    # If host leaves, close the lobby.
    lobby = await session.get(Lobby, lobby_id)
    if lobby and lobby.host_user_id == user.id:
        lobby.closed = True


@router.post("/{lobby_id}/heartbeat", status_code=status.HTTP_204_NO_CONTENT)
async def heartbeat(
    lobby_id: str,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> None:
    lobby = await session.get(Lobby, lobby_id)
    if lobby is None or lobby.host_user_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "not host")
    lobby.last_heartbeat = datetime.now(timezone.utc)


@router.post("/matchmake", response_model=LobbyJoinOut)
async def matchmake(
    body: MatchmakeIn,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> LobbyJoinOut:
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=_HEARTBEAT_STALE_SECONDS)
    # Pick the fullest joinable lobby to pack players together.
    cte = (
        select(Lobby, func.count(LobbyMember.id).label("pc"))
        .join(LobbyMember, LobbyMember.lobby_id == Lobby.id, isouter=True)
        .where(
            Lobby.region == body.region, Lobby.scene == body.scene,
            Lobby.mode == body.mode, Lobby.closed.is_(False),
            Lobby.last_heartbeat >= cutoff,
        )
        .group_by(Lobby.id)
    )
    candidates = (await session.execute(cte)).all()
    best: Lobby | None = None
    best_pc = -1
    for lobby, pc in candidates:
        if pc >= lobby.max_players:
            continue
        if pc > best_pc:
            best = lobby
            best_pc = pc
    if best is not None:
        return await join_lobby(best.id, user=user, session=session)
    # None fits: spin up a new one.
    create_body = LobbyCreateIn(
        name=f"{user.display_name}'s lobby", mode=body.mode,
        region=body.region, scene=body.scene,
    )
    return await create_lobby(create_body, user=user, session=session)
