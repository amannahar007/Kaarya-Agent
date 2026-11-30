"""Lightweight in-memory TTL cache for read-heavy inventory and balance lookups."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from typing import Any


@dataclass(slots=True)
class _CacheEntry:
    value: Any
    expires_at: float


class TTLReadCache:
    """Async-safe TTL cache with prefix invalidation and hit/miss counters."""

    def __init__(self, default_ttl_seconds: float = 15.0, max_entries: int = 512) -> None:
        self.default_ttl = max(0.0, float(default_ttl_seconds))
        self.max_entries = max(16, max_entries)
        self._store: dict[str, _CacheEntry] = {}
        self._lock = asyncio.Lock()
        self.hits = 0
        self.misses = 0

    async def get(self, key: str, now: float | None = None) -> Any | None:
        if self.default_ttl <= 0:
            self.misses += 1
            return None
        ts = now if now is not None else time.monotonic()
        async with self._lock:
            entry = self._store.get(key)
            if entry is None:
                self.misses += 1
                return None
            if entry.expires_at <= ts:
                del self._store[key]
                self.misses += 1
                return None
            self.hits += 1
            return entry.value

    async def set(self, key: str, value: Any, ttl_seconds: float | None = None, now: float | None = None) -> None:
        ttl = self.default_ttl if ttl_seconds is None else max(0.0, float(ttl_seconds))
        if ttl <= 0:
            return
        ts = now if now is not None else time.monotonic()
        async with self._lock:
            if len(self._store) >= self.max_entries:
                # Evict expired entries first, then oldest insertion key
                expired = [k for k, v in self._store.items() if v.expires_at <= ts]
                for k in expired:
                    del self._store[k]
                if len(self._store) >= self.max_entries:
                    oldest_key = next(iter(self._store))
                    del self._store[oldest_key]
            self._store[key] = _CacheEntry(value=value, expires_at=ts + ttl)

    async def invalidate_prefix(self, prefix: str) -> int:
        async with self._lock:
            keys = [k for k in self._store if k.startswith(prefix)]
            for k in keys:
                del self._store[k]
            return len(keys)

    async def clear(self) -> None:
        async with self._lock:
            self._store.clear()
