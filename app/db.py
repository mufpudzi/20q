"""SQLite persistence with explicit connections and no hidden global state."""
from __future__ import annotations

import json
import os
import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = Path(__file__).with_name("schema.sql")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:20]}"


class Database:
    def __init__(self, path: str | Path | None = None):
        configured = path or os.getenv("DATABASE_PATH", "data/20q.db")
        self.path = Path(configured)
        if self.path != Path(":memory:") and not self.path.is_absolute():
            self.path = ROOT / self.path
        if self.path != Path(":memory:"):
            self.path.parent.mkdir(parents=True, exist_ok=True)

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        return conn

    def init(self) -> None:
        with self.connect() as conn:
            conn.executescript(SCHEMA.read_text())

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        conn = self.connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def fetch_one(self, query: str, params: tuple[Any, ...] = ()) -> sqlite3.Row | None:
        with self.connect() as conn:
            return conn.execute(query, params).fetchone()

    def fetch_all(self, query: str, params: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
        with self.connect() as conn:
            return list(conn.execute(query, params).fetchall())

    def execute(self, query: str, params: tuple[Any, ...] = ()) -> int:
        with self.transaction() as conn:
            cur = conn.execute(query, params)
            return cur.rowcount

    def audit(self, actor: str, action: str, object_type: str, object_id: str, details: dict[str, Any]) -> None:
        self.execute(
            "INSERT INTO audit_logs(id, actor, action, object_type, object_id, details_json, created_at) VALUES (?,?,?,?,?,?,?)",
            (new_id("audit"), actor, action, object_type, object_id, json.dumps(details, sort_keys=True), utc_now()),
        )
