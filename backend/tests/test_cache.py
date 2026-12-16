"""Tests for SQLite WAL TTL cache."""
from pathlib import Path
import time

from app.cache import CacheStore, make_key


def test_cache_set_get_and_expiry(tmp_path: Path):
    store = CacheStore(tmp_path / "cache.db")
    key = make_key("analyze", "mumbai")
    store.set("satellite", key, {"uhi": 3.4}, ttl_seconds=60)
    assert store.get("satellite", key) == {"uhi": 3.4}
    assert store.stats()["hits"] == 1

    # Expired entry
    exp_key = make_key("analyze", "expired")
    store.set("satellite", exp_key, {"uhi": 1.0}, ttl_seconds=1)
    # Manually backdate expires_at to test pruning deterministically without sleeping
    conn = store._connect()
    conn.execute("UPDATE cache_entries SET expires_at = ? WHERE cache_key = ?", (time.time() - 10, exp_key))
    conn.commit()
    conn.close()

    assert store.get("satellite", exp_key) is None
    assert store.prune_expired() == 0  # already deleted on read
