"""User lookup, profile update, friends — replacement for Oculus Users + Friends."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_session
from ..models import Friend, User
from ..schemas import FriendOut, FriendRequestIn, UserOut, UserUpdateIn
from ..security import current_user

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/{user_id}", response_model=UserOut)
async def get_user(
    user_id: int,
    _: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> UserOut:
    row = await session.get(User, user_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such user")
    return UserOut.model_validate(row)


@router.patch("/me", response_model=UserOut)
async def update_me(
    body: UserUpdateIn,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> UserOut:
    if body.display_name is not None:
        user.display_name = body.display_name
    if body.avatar_url is not None:
        user.avatar_url = body.avatar_url
    await session.flush()
    return UserOut.model_validate(user)


@router.get("/", response_model=list[UserOut])
async def search_users(
    q: str,
    _: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> list[UserOut]:
    like = f"%{q}%"
    rows = (
        await session.execute(
            select(User)
            .where(or_(User.username.ilike(like), User.display_name.ilike(like)))
            .limit(50)
        )
    ).scalars().all()
    return [UserOut.model_validate(r) for r in rows]


@router.post("/me/friends", response_model=FriendOut)
async def add_friend(
    body: FriendRequestIn,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> FriendOut:
    if body.friend_id == user.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "cannot friend yourself")
    other = await session.get(User, body.friend_id)
    if other is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such user")

    outgoing = (await session.execute(
        select(Friend).where(and_(Friend.user_id == user.id, Friend.friend_id == body.friend_id))
    )).scalar_one_or_none()
    if outgoing is not None:
        # Already requested.
        return FriendOut(user=UserOut.model_validate(other), accepted=outgoing.accepted,
                         pending_direction="mutual" if outgoing.accepted else "outgoing")

    # If there's an incoming request from the other side, accept it mutually.
    incoming = (await session.execute(
        select(Friend).where(and_(Friend.user_id == body.friend_id, Friend.friend_id == user.id))
    )).scalar_one_or_none()
    accepted = incoming is not None
    session.add(Friend(user_id=user.id, friend_id=body.friend_id, accepted=accepted))
    if incoming is not None and not incoming.accepted:
        incoming.accepted = True
    await session.flush()
    return FriendOut(
        user=UserOut.model_validate(other),
        accepted=accepted,
        pending_direction="mutual" if accepted else "outgoing",
    )


@router.delete("/me/friends/{friend_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_friend(
    friend_id: int,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> None:
    rows = (await session.execute(
        select(Friend).where(or_(
            and_(Friend.user_id == user.id, Friend.friend_id == friend_id),
            and_(Friend.user_id == friend_id, Friend.friend_id == user.id),
        ))
    )).scalars().all()
    for r in rows:
        await session.delete(r)


@router.get("/me/friends", response_model=list[FriendOut])
async def list_friends(
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> list[FriendOut]:
    # Any Friend row where I am on either side; accepted=true → mutual; pending → direction.
    rows = (await session.execute(
        select(Friend).where(or_(Friend.user_id == user.id, Friend.friend_id == user.id))
    )).scalars().all()
    out: list[FriendOut] = []
    for r in rows:
        other_id = r.friend_id if r.user_id == user.id else r.user_id
        other = await session.get(User, other_id)
        if other is None:
            continue
        if r.accepted:
            direction = "mutual"
        else:
            direction = "outgoing" if r.user_id == user.id else "incoming"
        out.append(FriendOut(user=UserOut.model_validate(other), accepted=r.accepted, pending_direction=direction))
    return out
