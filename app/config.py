"""Application configuration. No secret values are read by business services."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

TRUE = {"1", "true", "yes", "on"}


def env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    return default if value is None else value.strip().lower() in TRUE


@dataclass(frozen=True)
class Settings:
    app_env: str
    app_secret_key: str
    database_path: str
    export_dir: Path
    timezone: str
    outreach_live: bool
    twenty_live_writes: bool
    twenty_base_url: str
    public_app_base_url: str
    sender_name: str
    sender_email: str

    @classmethod
    def from_env(cls) -> Settings:
        return cls(
            app_env=os.getenv("APP_ENV", "development"),
            app_secret_key=os.getenv("APP_SECRET_KEY", "local-development-only"),
            database_path=os.getenv("DATABASE_PATH", "data/20q.db"),
            export_dir=Path(os.getenv("EXPORT_DIR", "exports")),
            timezone=os.getenv("APP_TIMEZONE", "America/New_York"),
            outreach_live=env_bool("OUTREACH_LIVE"),
            twenty_live_writes=env_bool("TWENTY_LIVE_WRITES"),
            twenty_base_url=os.getenv(
                "TWENTY_BASE_URL",
                "http://twenty-twenty-server.hyperplane-twenty.svc.cluster.local:3000",
            ),
            public_app_base_url=os.getenv("PUBLIC_APP_BASE_URL", "http://localhost:8787").rstrip("/"),
            sender_name=os.getenv("GMAIL_SENDER_NAME", "Jack M."),
            sender_email=os.getenv("GMAIL_SENDER_EMAIL", "jackm@shakudo.io"),
        )
