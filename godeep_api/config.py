"""Environment-driven runtime config."""
from __future__ import annotations

import os
import secrets
from pathlib import Path


class Settings:
    def __init__(self) -> None:
        self.db_url: str = os.getenv("GODEEP_DB_URL", "sqlite+aiosqlite:///./godeep.db")
        self.bundles_dir: Path = Path(os.getenv("GODEEP_BUNDLES_DIR", "./bundles")).resolve()
        self.jwt_secret: str = os.getenv("GODEEP_JWT_SECRET", secrets.token_urlsafe(32))
        self.jwt_alg: str = "HS256"
        self.token_ttl_seconds: int = int(os.getenv("GODEEP_TOKEN_TTL", "3600"))
        self.host: str = os.getenv("GODEEP_HOST", "0.0.0.0")
        self.port: int = int(os.getenv("GODEEP_PORT", "8080"))
        self.app_id: str = os.getenv("GODEEP_APP_ID", "com.TrassGames.GoDeep")
        self.min_client_version: str = os.getenv("GODEEP_MIN_CLIENT", "0.0.2")
        self.master_server_name: str = "GoDeep-Master"
        self.enable_voice_moderation: bool = os.getenv("GODEEP_VOICE_MODERATION", "1") == "1"


settings = Settings()
