"""VoicePatrol replacement: reports, mutes, moderation queries.

The game's VoiceChatManager calls DoVoicePatrolUpdate on a timer and OnJoinedRoom on session start.
Here we expose:
  - status/{user_id}: is this user muted? (clients poll this before unmuting a peer)
  - reports: file a report against a target
  - mutes (admin): set/unset mutes manually
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_session
from ..models import User, VoiceMute, VoiceReport
from ..schemas import VoiceReportIn, VoiceReportOut, VoiceStatusOut
from ..security import current_user

router = APIRouter(prefix="/voicepatrol", tags=["voicepatrol"])


@router.get("/status/{user_id}", response_model=VoiceStatusOut)
async def voice_status(
    user_id: int,
    _: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> VoiceStatusOut:
    row = (await session.execute(select(VoiceMute).where(VoiceMute.user_id == user_id))).scalar_one_or_none()
    if row is None:
        return VoiceStatusOut(user_id=user_id, muted=False)
    now = datetime.now(timezone.utc)
    if row.expires_at is not None and row.expires_at <= now:
        await session.delete(row)
        return VoiceStatusOut(user_id=user_id, muted=False)
    return VoiceStatusOut(user_id=user_id, muted=True, reason=row.reason, expires_at=row.expires_at)


@router.post("/reports", response_model=VoiceReportOut, status_code=status.HTTP_201_CREATED)
async def report(
    body: VoiceReportIn,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> VoiceReportOut:
    if body.target_id == user.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "cannot report yourself")
    target = await session.get(User, body.target_id)
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such target")
    row = VoiceReport(
        reporter_id=user.id, target_id=body.target_id, lobby_id=body.lobby_id,
        reason=body.reason, details=body.details, evidence_url=body.evidence_url,
    )
    session.add(row)
    await session.flush()

    # Auto-mute policy: three open reports in the last hour → 1-hour mute.
    hour_ago = datetime.now(timezone.utc) - timedelta(hours=1)
    open_count = (await session.execute(
        select(VoiceReport).where(
            VoiceReport.target_id == body.target_id,
            VoiceReport.resolved.is_(False),
            VoiceReport.created_at >= hour_ago,
        )
    )).scalars().all()
    if len(open_count) >= 3:
        existing = (await session.execute(
            select(VoiceMute).where(VoiceMute.user_id == body.target_id)
        )).scalar_one_or_none()
        expires = datetime.now(timezone.utc) + timedelta(hours=1)
        if existing is None:
            session.add(VoiceMute(user_id=body.target_id, reason="auto:reports", expires_at=expires))
        else:
            existing.expires_at = expires
            existing.reason = "auto:reports"

    return VoiceReportOut(
        id=row.id, reporter_id=row.reporter_id, target_id=row.target_id,
        reason=row.reason, resolved=row.resolved, created_at=row.created_at,
    )


@router.get("/reports/me", response_model=list[VoiceReportOut])
async def my_reports(
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> list[VoiceReportOut]:
    rows = (await session.execute(
        select(VoiceReport).where(VoiceReport.reporter_id == user.id).order_by(VoiceReport.created_at.desc()).limit(50)
    )).scalars().all()
    return [
        VoiceReportOut(
            id=r.id, reporter_id=r.reporter_id, target_id=r.target_id,
            reason=r.reason, resolved=r.resolved, created_at=r.created_at,
        ) for r in rows
    ]
