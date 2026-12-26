"""Pydantic request/response schemas, grouped by endpoint family."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


# ---- auth ----

class RegisterIn(BaseModel):
    username: str = Field(min_length=3, max_length=32)
    password: str = Field(min_length=6, max_length=128)
    display_name: str | None = Field(default=None, max_length=80)


class OculusLoginIn(BaseModel):
    oculus_id: str = Field(min_length=1, max_length=64)
    oculus_nonce: str = Field(min_length=1, max_length=256)
    display_name: str = Field(min_length=1, max_length=80)


class LoginIn(BaseModel):
    username: str
    password: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "Bearer"
    expires_at: datetime
    user_id: int


# ---- users ----

class UserOut(BaseModel):
    id: int
    username: str
    display_name: str
    avatar_url: str | None = None
    oculus_id: str | None = None

    class Config:
        from_attributes = True


class UserUpdateIn(BaseModel):
    display_name: str | None = Field(default=None, max_length=80)
    avatar_url: str | None = Field(default=None, max_length=512)


# ---- friends ----

class FriendRequestIn(BaseModel):
    friend_id: int


class FriendOut(BaseModel):
    user: UserOut
    accepted: bool
    pending_direction: str  # "incoming" | "outgoing" | "mutual"


# ---- entitlements ----

class EntitlementOut(BaseModel):
    sku: str
    granted_at: datetime
    expires_at: datetime | None = None
    active: bool


class EntitlementCheckOut(BaseModel):
    user_id: int
    sku: str
    entitled: bool


# ---- leaderboards ----

class ScoreIn(BaseModel):
    board: str = Field(min_length=1, max_length=64)
    score: int
    extra: dict[str, Any] | None = None


class ScoreEntry(BaseModel):
    rank: int
    user_id: int
    display_name: str
    score: int
    extra: dict[str, Any] | None = None
    submitted_at: datetime


class LeaderboardPage(BaseModel):
    board: str
    page: int
    page_size: int
    total: int
    entries: list[ScoreEntry]


# ---- lobbies ----

class LobbyCreateIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    mode: str = Field(default="public", pattern=r"^(public|private|invite)$")
    region: str = Field(default="us", max_length=16)
    scene: str = Field(default="default", max_length=64)
    max_players: int = Field(default=8, ge=1, le=64)
    properties: dict[str, Any] | None = None


class LobbyOut(BaseModel):
    id: str
    name: str
    mode: str
    region: str
    scene: str
    max_players: int
    player_count: int
    host_user_id: int
    properties: dict[str, Any] | None = None
    created_at: datetime
    photon_room_name: str
    joinable: bool


class LobbyListOut(BaseModel):
    region: str
    lobbies: list[LobbyOut]
    total: int


class LobbyJoinOut(BaseModel):
    lobby: LobbyOut
    photon_room_name: str
    photon_token: str
    user_id: int


class MatchmakeIn(BaseModel):
    region: str = Field(default="us")
    scene: str = Field(default="default")
    mode: str = Field(default="public")
    max_ping_ms: int | None = None


# ---- player data ----

class PlayerDataOut(BaseModel):
    user_id: int
    version: int
    save_blob: dict[str, Any]
    inventory: dict[str, Any]
    stats: dict[str, Any]
    settings: dict[str, Any]
    updated_at: datetime


class PlayerDataPatchIn(BaseModel):
    save_blob: dict[str, Any] | None = None
    inventory: dict[str, Any] | None = None
    stats: dict[str, Any] | None = None
    settings: dict[str, Any] | None = None
    expected_version: int | None = None


# ---- voice patrol ----

class VoiceReportIn(BaseModel):
    target_id: int
    lobby_id: str | None = None
    reason: str = Field(max_length=64)
    details: str | None = Field(default=None, max_length=4096)
    evidence_url: str | None = Field(default=None, max_length=512)


class VoiceReportOut(BaseModel):
    id: int
    reporter_id: int
    target_id: int
    reason: str
    resolved: bool
    created_at: datetime


class VoiceStatusOut(BaseModel):
    user_id: int
    muted: bool
    reason: str | None = None
    expires_at: datetime | None = None


# ---- telemetry ----

class TelemetryIn(BaseModel):
    event: str = Field(min_length=1, max_length=64)
    payload: dict[str, Any] = Field(default_factory=dict)


# ---- assets / bundles ----

class BundleEntry(BaseModel):
    name: str
    size: int
    hash: str
    url: str


class BundleManifest(BaseModel):
    catalog_version: str
    bundles: list[BundleEntry]


# ---- meta ----

class HealthOut(BaseModel):
    ok: bool
    version: str
    service: str
    uptime_s: float
