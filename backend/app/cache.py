"""Thread-safe persistent SQLite WAL TTL cache."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Optional

from app.config import get_settings


def make_key(*parts: Any) -> str:
    """Create a deterministic SHA-256 hex key from arbitrary parts."""
    raw = json.dumps(parts, sort_keys=True, default=str, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class CacheStore:
    """Persistent SQLite-backed JSON TTL cache with WAL mode and hit/miss metrics."""

    def __init__(self, db_path: Path, max_entries: int = 5_000):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.max_entries = max(1, int(max_entries))
        self._lock = threading.RLock()
        self._hits = 0
        self._misses = 0
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0, check_same_thread=False)
        conn.execute("PRAGMA busy_timeout=30000;")
        return conn

    def _init_schema(self) -> None:
        with self._lock:
            conn = self._connect()
            try:
                conn.execute("PRAGMA journal_mode=WAL;")
                conn.execute("PRAGMA synchronous=NORMAL;")
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS cache_entries (
                        namespace TEXT NOT NULL,
                        cache_key TEXT NOT NULL,
                        payload TEXT NOT NULL,
                        created_at REAL NOT NULL,
                        expires_at REAL NOT NULL,
                        PRIMARY KEY (namespace, cache_key)
                    )
                    """
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_cache_expires ON cache_entries (expires_at)"
                )
                conn.commit()
            finally:
                conn.close()

    def get(self, namespace: str, key: str) -> Optional[Any]:
        """Fetch cached value if present and unexpired, else None."""
        now = time.time()
        with self._lock:
            conn = self._connect()
            try:
                row = conn.execute(
                    "SELECT payload, expires_at FROM cache_entries WHERE namespace = ? AND cache_key = ?",
                    (namespace, key),
                ).fetchone()
                if row is None:
                    self._misses += 1
                    return None
                payload_str, expires_at = row
                if expires_at <= now:
                    conn.execute(
                        "DELETE FROM cache_entries WHERE namespace = ? AND cache_key = ?",
                        (namespace, key),
                    )
                    conn.commit()
                    self._misses += 1
                    return None
                self._hits += 1
                return json.loads(payload_str)
            finally:
                conn.close()

    def set(self, namespace: str, key: str, value: Any, ttl_seconds: int) -> None:
        """Store JSON-serializable value with a TTL in seconds and bounded capacity."""
        now = time.time()
        expires_at = now + max(1, int(ttl_seconds))
        payload_str = json.dumps(value, default=str, ensure_ascii=False)
        with self._lock:
            conn = self._connect()
            try:
                conn.execute("DELETE FROM cache_entries WHERE expires_at <= ?", (now,))
                conn.execute(
                    """
                    INSERT INTO cache_entries (namespace, cache_key, payload, created_at, expires_at)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(namespace, cache_key) DO UPDATE SET
                        payload = excluded.payload,
                        created_at = excluded.created_at,
                        expires_at = excluded.expires_at
                    """,
                    (namespace, key, payload_str, now, expires_at),
                )
                count = conn.execute("SELECT COUNT(*) FROM cache_entries").fetchone()[0]
                if count > self.max_entries:
                    excess = count - self.max_entries
                    conn.execute(
                        """
                        DELETE FROM cache_entries WHERE rowid IN (
                            SELECT rowid FROM cache_entries ORDER BY created_at ASC LIMIT ?
                        )
                        """,
                        (excess,),
                    )
                conn.commit()
            finally:
                conn.close()

    def delete(self, namespace: str, key: str) -> None:
        """Delete a single cache entry."""
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    "DELETE FROM cache_entries WHERE namespace = ? AND cache_key = ?",
                    (namespace, key),
                )
                conn.commit()
            finally:
                conn.close()

    def clear_namespace(self, namespace: str) -> int:
        """Delete all cached entries within a namespace and return removed count."""
        with self._lock:
            conn = self._connect()
            try:
                cur = conn.execute(
                    "DELETE FROM cache_entries WHERE namespace = ?",
                    (namespace,),
                )
                conn.commit()
                return cur.rowcount or 0
            finally:
                conn.close()

    def prune_expired(self) -> int:
        """Delete all expired entries and return removed count."""
        now = time.time()
        with self._lock:
            conn = self._connect()
            try:
                cur = conn.execute("DELETE FROM cache_entries WHERE expires_at <= ?", (now,))
                conn.commit()
                return cur.rowcount or 0
            finally:
                conn.close()

    def stats(self) -> dict[str, Any]:
        """Return cache statistics."""
        with self._lock:
            conn = self._connect()
            try:
                count = conn.execute("SELECT COUNT(*) FROM cache_entries").fetchone()[0]
            finally:
                conn.close()
            return {
                "hits": self._hits,
                "misses": self._misses,
                "entries": int(count),
                "db_path": str(self.db_path),
            }


_cache_instance: Optional[CacheStore] = None
_cache_lock = threading.Lock()


def get_cache() -> CacheStore:
    """Return process-wide singleton CacheStore."""
    global _cache_instance
    with _cache_lock:
        if _cache_instance is None:
            settings = get_settings()
            _cache_instance = CacheStore(
                settings.resolved_cache_path(),
                max_entries=settings.cache_max_entries,
            )
        return _cache_instance


def reset_cache_for_tests(db_path: Path, max_entries: int = 5_000) -> CacheStore:
    """Override singleton CacheStore (intended for pytest fixtures)."""
    global _cache_instance
    with _cache_lock:
        _cache_instance = CacheStore(db_path, max_entries=max_entries)
        return _cache_instance
