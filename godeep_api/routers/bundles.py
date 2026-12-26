"""Asset bundle manifest + download — Addressables content catalog replacement.

Serves a manifest derived from files in GODEEP_BUNDLES_DIR, and streams the bundle bytes on
GET /bundles/{name}. The client's WebRequestManager can swap in /bundles for the Addressables
RemoteBuildPath.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import FileResponse

from ..config import settings
from ..models import User
from ..schemas import BundleEntry, BundleManifest
from ..security import current_user

router = APIRouter(prefix="/bundles", tags=["bundles"])


def _bundle_files() -> list[Path]:
    root = settings.bundles_dir
    if not root.exists():
        return []
    return sorted([p for p in root.iterdir() if p.is_file() and p.suffix in {".bundle", ".bin", ".hash"}])


def _hash_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for block in iter(lambda: f.read(1 << 16), b""):
            h.update(block)
    return h.hexdigest()


@router.get("/manifest", response_model=BundleManifest)
async def manifest(user: User = Depends(current_user)) -> BundleManifest:
    _ = user  # auth required
    files = _bundle_files()
    entries = [
        BundleEntry(name=p.name, size=p.stat().st_size, hash=_hash_file(p), url=f"/bundles/{p.name}")
        for p in files
    ]
    catalog_version = hashlib.sha256(
        b"|".join(f"{e.name}:{e.hash}".encode() for e in entries) or b""
    ).hexdigest()[:16]
    return BundleManifest(catalog_version=catalog_version, bundles=entries)


@router.get("/{name}")
async def download(name: str, user: User = Depends(current_user)):
    _ = user
    # Reject traversal — no slashes or parent-dir hops.
    if "/" in name or ".." in name or "\\" in name:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "bad name")
    path = settings.bundles_dir / name
    if not path.exists() or not path.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such bundle")
    return FileResponse(path, media_type="application/octet-stream", filename=name)
