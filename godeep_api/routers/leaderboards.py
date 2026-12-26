"""Leaderboards — replacement for Oculus Leaderboards.*."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_session
from ..models import LeaderboardEntry, User
from ..schemas import LeaderboardPage, ScoreEntry, ScoreIn
from ..security import current_user

router = APIRouter(prefix="/leaderboards", tags=["leaderboards"])


@router.post("/scores", status_code=status.HTTP_201_CREATED)
async def submit_score(
    body: ScoreIn,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> dict:
    # Keep only the best score per (user, board).
    existing = (await session.execute(
        select(LeaderboardEntry).where(
            LeaderboardEntry.user_id == user.id, LeaderboardEntry.board == body.board
        )
    )).scalar_one_or_none()
    if existing is None:
        session.add(LeaderboardEntry(user_id=user.id, board=body.board, score=body.score, extra=body.extra))
        kept = body.score
        updated = True
    elif body.score > existing.score:
        existing.score = body.score
        existing.extra = body.extra
        kept = body.score
        updated = True
    else:
        kept = existing.score
        updated = False
    return {"board": body.board, "submitted": body.score, "best": kept, "updated": updated}


@router.get("/{board}", response_model=LeaderboardPage)
async def get_board(
    board: str,
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    user: User = Depends(current_user),  # auth required to pull boards, same as Oculus
    session: AsyncSession = Depends(get_session),
) -> LeaderboardPage:
    total = (await session.execute(
        select(func.count()).select_from(LeaderboardEntry).where(LeaderboardEntry.board == board)
    )).scalar_one()
    offset = (page - 1) * page_size
    rows = (await session.execute(
        select(LeaderboardEntry, User).join(User, User.id == LeaderboardEntry.user_id)
        .where(LeaderboardEntry.board == board)
        .order_by(LeaderboardEntry.score.desc(), LeaderboardEntry.submitted_at.asc())
        .offset(offset).limit(page_size)
    )).all()
    entries = [
        ScoreEntry(
            rank=offset + i + 1,
            user_id=u.id,
            display_name=u.display_name,
            score=e.score,
            extra=e.extra,
            submitted_at=e.submitted_at,
        )
        for i, (e, u) in enumerate(rows)
    ]
    _ = user  # auth check only
    return LeaderboardPage(board=board, page=page, page_size=page_size, total=total, entries=entries)


@router.get("/{board}/me", response_model=ScoreEntry)
async def my_rank(
    board: str,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> ScoreEntry:
    row = (await session.execute(
        select(LeaderboardEntry).where(
            LeaderboardEntry.board == board, LeaderboardEntry.user_id == user.id
        )
    )).scalar_one_or_none()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no entry yet")
    # Rank = 1 + count of entries with strictly higher score.
    higher = (await session.execute(
        select(func.count()).select_from(LeaderboardEntry).where(
            LeaderboardEntry.board == board, LeaderboardEntry.score > row.score
        )
    )).scalar_one()
    return ScoreEntry(
        rank=higher + 1,
        user_id=user.id,
        display_name=user.display_name,
        score=row.score,
        extra=row.extra,
        submitted_at=row.submitted_at,
    )
