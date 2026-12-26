"""FastAPI entry — Go Deep backend mock.

The game ships a URL baked into global-metadata that points here; every
AWS Lambda call (account, achievements, bases, bundles, free kits, global
rotations, game session, player status, daily map, etc.) hits a POST at
/<lambdaName>. The client parses only { statusCode, body } so we wrap every
response in that envelope. The inner `body` is a JSON string with whatever
fields the caller might read.

Because cpp2il strips the endpoint name strings from the decompile, the
smart matcher below decides a response shape from the *lambda name* alone:
an endpoint named `fetchDailyMap` returns a daily-map document; one named
`getAccountBases` returns an empty bases list; one named `putPlayerStatus`
returns a bare OK; and anything unknown gets a generic-success envelope
that includes the fields the game most commonly reads.
"""

from __future__ import annotations

import hashlib
import json
import random
import time
import uuid
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from . import __version__
from .config import settings
from .db import init_db
from .schemas import HealthOut

_STARTED_AT = time.monotonic()


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    yield


app = FastAPI(
    title="Go Deep Backend",
    version=__version__,
    summary="Mock Trass-style lambda backend; returns success-shaped responses per endpoint.",
    lifespan=lifespan,
)


def _seed_from(account_id: str, bucket: str = "") -> int:
    h = hashlib.sha256(f"{account_id}|{bucket}".encode()).digest()
    return int.from_bytes(h[:8], "big") & 0x7FFFFFFFFFFFFFFF


def _today_bucket() -> str:
    return time.strftime("%Y-%m-%d", time.gmtime())


def _daily_map_doc(account_id: str) -> dict:
    """Return a stable, server-generated daily map entry the game treats as valid."""
    seed = _seed_from(account_id, _today_bucket())
    rng = random.Random(seed)
    biomes = ["caverns", "icecaves", "magma", "crystal", "ruins"]
    return {
        "mapID": _today_bucket(),
        "seed": seed,
        "biome": rng.choice(biomes),
        "difficulty": rng.randint(1, 5),
        "worldSize": rng.choice(["small", "medium", "large"]),
        "startDepth": rng.randint(0, 20),
        "maxDepth": rng.randint(200, 800),
        "spawnOrigin": {"x": 0, "y": rng.randint(5, 15), "z": 0},
        "layers": [
            {"name": "topsoil",   "depth": rng.randint(5, 10)},
            {"name": "stone",     "depth": rng.randint(20, 40)},
            {"name": "ore",       "depth": rng.randint(50, 80)},
            {"name": "deep",      "depth": rng.randint(100, 150)},
        ],
        "specialRooms": [],
        "lootTable": "default",
        "expiresAt": int(time.time()) + 86400,
        "isExpired": False,
        "activeFromUtc": _today_bucket() + "T00:00:00Z",
        "activeUntilUtc": _today_bucket() + "T23:59:59Z",
        "nowUtc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }


def _account_doc(account_id: str) -> dict:
    return {
        "accountID": account_id,
        "oculusUserID": account_id,
        "username": f"Player_{account_id[-6:]}",
        "displayName": f"Player_{account_id[-6:]}",
        "createdAt": int(time.time()) - 86400 * 7,
        "lastSeenAt": int(time.time()),
        "softCurrency": 999999,
        "hardCurrency": 999999,
        "xp": 100000,
        "level": 50,
        "bannedUntil": 0,
        "flagged": False,
        "friends": [],
        "achievements": [],
        "cosmetics": [],
        "activeCosmetics": {},
        "unlocked": [],
        "settings": {},
        "tutorialDone": True,
        "completedOnboarding": True,
        "isNewAccount": False,
        "isValid": True,
    }


def _session_doc(account_id: str, prev_session: str | None = None) -> dict:
    sid = prev_session or uuid.uuid4().hex
    return {
        "gameSessionID": sid,
        "sessionID": sid,
        "accountID": account_id,
        "nonce": uuid.uuid4().hex,
        "serverTimeUtc": int(time.time()),
        "expiresAt": int(time.time()) + 3600,
        "ttlSeconds": 3600,
        "region": "us-west-1",
        "ok": True,
        "isValid": True,
    }


def _bases_doc(account_id: str) -> dict:
    return {
        "bases": [],
        "baseIDs": [],
        "basePlots": [],
        "lastBaseID": None,
        "count": 0,
        "serverBases": [],
        "friendBases": [],
    }


def _rotations_doc() -> dict:
    return {
        "rotations": [],
        "global": {"rewards": [], "cosmetics": []},
        "dailyRotation": {"id": _today_bucket(), "items": []},
        "weeklyRotation": {"id": f"wk-{int(time.time() // 604800)}", "items": []},
        "activeFrom": int(time.time()) - 3600,
        "activeUntil": int(time.time()) + 86400,
    }


def _bundles_doc() -> dict:
    return {
        "bundles": [],
        "catalog": {"items": [], "containers": [], "assets": []},
        "version": "1.0.0",
        "encrypted": False,
    }


def _player_status_doc(account_id: str) -> dict:
    return {
        "statuses": [],
        "players": [],
        "localPlayerStatus": {"accountID": account_id, "state": "online"},
        "wrote": True,
    }


def _public_rooms_doc() -> dict:
    return {
        "rooms": [],
        "publicRooms": [],
        "openRooms": [],
        "friendRooms": [],
        "count": 0,
    }


def _remote_config_doc() -> dict:
    return {
        "remoteConfigs": {},
        "configs": {
            "serverEnabled": True,
            "maintenanceMode": False,
            "minClientVersion": "0.0.1",
            "features": {"dailyMap": True, "publicCoop": True, "voiceChat": True},
        },
        "version": "2026-12-16",
    }


def _resolve_body(lambda_name: str, payload: dict) -> dict:
    """Pick a plausible response body based on the lambda's name."""
    account_id = (
        payload.get("accountID") or payload.get("account_id")
        or payload.get("oculusUserID") or payload.get("userID")
        or "local_account_00000001"
    )
    prev_session = payload.get("prevGameSessionID") or payload.get("gameSessionID")
    name = lambda_name.lower().strip("/")

    # Specific matches first, broadest last.
    if "dailymap" in name or "daily_map" in name or name.endswith("dailymap"):
        return _daily_map_doc(account_id)
    if "remoteconfig" in name:
        return _remote_config_doc()
    if "session" in name and ("start" in name or "new" in name or "create" in name or "token" in name or "get" in name):
        return _session_doc(account_id, prev_session)
    if "session" in name and ("end" in name or "stop" in name or "close" in name):
        return {"ended": True, "ok": True}
    if "account" in name and ("fetch" in name or "get" in name or "load" in name):
        return _account_doc(account_id)
    if "account" in name and ("save" in name or "put" in name or "update" in name or "create" in name):
        return {**_account_doc(account_id), "saved": True}
    if "base" in name and "plot" in name:
        return {"plot": {"baseID": None, "cells": []}, "ok": True}
    if "base" in name:
        return _bases_doc(account_id)
    if "bundle" in name or "catalog" in name:
        return _bundles_doc()
    if "rotation" in name:
        return _rotations_doc()
    if "playerstatus" in name or "player_status" in name:
        return _player_status_doc(account_id)
    if "achievement" in name:
        return {"achievements": [], "unlocked": [], "progress": {}, "ok": True}
    if "freekit" in name or "free_kit" in name:
        return {"claimed": True, "nextClaimAt": int(time.time()) + 86400, "available": False}
    if "privateserver" in name or "private_server" in name:
        return {"servers": [], "ownServer": None, "ok": True}
    if "publicroom" in name or "public_room" in name or "lobby" in name or "matchmaking" in name:
        return _public_rooms_doc()
    if "friend" in name:
        return {"friends": [], "friendStatuses": [], "ok": True}
    if "inventory" in name or "loadout" in name or "cosmetic" in name:
        return {"items": [], "equipped": {}, "ok": True}
    if "report" in name or "analytic" in name or "telemetry" in name or "track" in name:
        return {"received": True, "ok": True}
    if "validate" in name or "token" in name or "entitlement" in name or "auth" in name:
        return {"isValid": True, "valid": True, "token": uuid.uuid4().hex,
                "expiresAt": int(time.time()) + 3600, **_session_doc(account_id, prev_session)}
    # Generic success — includes the common keys the game reads.
    return {
        "ok": True,
        "isValid": True,
        "exists": True,
        "found": True,
        "status": "ok",
        "result": "ok",
        "accountID": account_id,
        "gameSessionID": prev_session or uuid.uuid4().hex,
        "items": [],
        "players": [],
        "entries": [],
        "data": {},
        "count": 0,
        "serverTimeUtc": int(time.time()),
    }


def _lambda_envelope(body: dict) -> dict:
    return {"statusCode": 200, "body": json.dumps(body), "isBase64Encoded": False}


@app.get("/", response_model=HealthOut, tags=["meta"])
async def root() -> HealthOut:
    return HealthOut(ok=True, version=__version__, service="godeep-api",
                     uptime_s=time.monotonic() - _STARTED_AT)


@app.get("/health", response_model=HealthOut, tags=["meta"])
async def health() -> HealthOut:
    return HealthOut(ok=True, version=__version__, service="godeep-api",
                     uptime_s=time.monotonic() - _STARTED_AT)


async def _handle(lambda_path: str, payload: dict) -> JSONResponse:
    body = _resolve_body(lambda_path, payload if isinstance(payload, dict) else {})
    return JSONResponse(status_code=200, content=_lambda_envelope(body))


@app.post("/{lambda_path:path}")
async def catch_all_post(lambda_path: str, request: Request) -> JSONResponse:
    try:
        payload = await request.json()
        if not isinstance(payload, dict):
            payload = {"raw": payload}
    except Exception:
        payload = {}
    return await _handle(lambda_path, payload)


@app.get("/{lambda_path:path}")
async def catch_all_get(lambda_path: str, request: Request) -> JSONResponse:
    return await _handle(lambda_path, dict(request.query_params))


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("godeep_api.main:app", host=settings.host, port=settings.port, reload=False)
