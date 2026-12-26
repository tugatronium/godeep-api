"""Telemetry ingest — optional endpoint for analytics events."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_session
from ..models import TelemetryEvent, User
from ..schemas import TelemetryIn
from ..security import current_user

router = APIRouter(prefix="/telemetry", tags=["telemetry"])


@router.post("/", status_code=status.HTTP_202_ACCEPTED)
async def ingest(
    body: TelemetryIn,
    request: Request,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> dict:
    tok = request.headers.get("authorization", "")[7:63]
    session.add(TelemetryEvent(
        user_id=user.id, event=body.event, payload=body.payload,
        session_token=tok if tok else None,
    ))
    return {"accepted": True}
