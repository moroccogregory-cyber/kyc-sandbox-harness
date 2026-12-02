"""Durable event log for the harness (SQLite, one file, no server).

Events live in a table so they survive a container restart instead of dying with the
process. Retention stays bounded (KEEP most recent rows) — this is a test harness, not a
database product. Path comes from EVENTS_DB, defaulting to <repo>/data/events.db.
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
from pathlib import Path
from typing import Any

KEEP = 500
_LOCK = threading.Lock()


def _path() -> Path:
    env = os.environ.get("EVENTS_DB", "").strip()
    p = Path(env) if env else Path(__file__).resolve().parent.parent / "data" / "events.db"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(_path(), check_same_thread=False, timeout=10)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute(
        """CREATE TABLE IF NOT EXISTS events (
               id INTEGER PRIMARY KEY AUTOINCREMENT,
               at REAL NOT NULL,
               provider TEXT NOT NULL,
               step TEXT,
               signature TEXT,
               result TEXT,
               webhook TEXT,
               extracted TEXT)"""
    )
    return conn


def add_event(*, at: float, provider: str, step: str | None, result: Any = None,
              webhook: Any = None, extracted: Any = None, signature: str | None = None) -> int:
    with _LOCK:
        conn = _connect()
        try:
            cur = conn.execute(
                "INSERT INTO events (at, provider, step, signature, result, webhook, extracted)"
                " VALUES (?,?,?,?,?,?,?)",
                (at, provider, step, signature,
                 json.dumps(result) if result is not None else None,
                 json.dumps(webhook) if webhook is not None else None,
                 json.dumps(extracted) if extracted else None),
            )
            conn.execute("DELETE FROM events WHERE id <= (SELECT MAX(id) - ? FROM events)", (KEEP,))
            conn.commit()
            return int(cur.lastrowid or 0)
        finally:
            conn.close()


def list_events(limit: int = 50) -> list[dict]:
    with _LOCK:
        conn = _connect()
        try:
            rows = conn.execute(
                "SELECT id, at, provider, step, signature, result, webhook, extracted"
                " FROM events ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        finally:
            conn.close()
    out = []
    for row in reversed(rows):
        ev = {"id": row[0], "at": row[1], "provider": row[2], "step": row[3], "signature": row[4]}
        for idx, key in ((5, "result"), (6, "webhook"), (7, "extracted")):
            if row[idx]:
                try:
                    ev[key] = json.loads(row[idx])
                except json.JSONDecodeError:
                    ev[key] = row[idx]
        out.append(ev)
    return out


def count() -> int:
    with _LOCK:
        conn = _connect()
        try:
            return int(conn.execute("SELECT COUNT(*) FROM events").fetchone()[0])
        finally:
            conn.close()
