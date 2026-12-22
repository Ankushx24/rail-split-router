"""Pure-stdlib thread-safe bounded in-memory TTL cache."""

from __future__ import annotations

import json
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from typing import Any


def make_cache_key(prefix: str, **params: Any) -> str:
    """Build a canonical normalized cache key from keyword parameters."""
    canonical = json.dumps(params, sort_keys=True, separators=(",", ":"), default=str)
    return f"{prefix}:{canonical}"


class TTLCache:
    """Bounded FIFO in-memory cache with per-entry TTL expiry.

    - Thread-safe via a single `threading.Lock`.
    - Evicts expired entries lazily on access and before evicting live entries when full.
    - When still at `max_size`, evicts the oldest-inserted entry (FIFO).
    - Setting `ttl_sec <= 0` or `max_size <= 0` disables caching.
    """

    def __init__(
        self,
        max_size: int = 256,
        ttl_sec: float = 60.0,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self._max_size = max(0, int(max_size))
        self._ttl_sec = max(0.0, float(ttl_sec))
        self._clock = clock if clock is not None else time.monotonic
        self._lock = threading.Lock()
        self._store: OrderedDict[str, tuple[float, Any]] = OrderedDict()
        self._hits = 0
        self._misses = 0

    @property
    def enabled(self) -> bool:
        return self._max_size > 0 and self._ttl_sec > 0.0

    def _purge_expired_locked(self, now: float) -> None:
        expired_keys = [key for key, (expires_at, _) in self._store.items() if now >= expires_at]
        for key in expired_keys:
            del self._store[key]

    def get(self, key: str) -> Any | None:
        """Return cached value if present and unexpired, else None."""
        with self._lock:
            if not self.enabled:
                self._misses += 1
                return None

            entry = self._store.get(key)
            if entry is None:
                self._misses += 1
                return None

            expires_at, value = entry
            if self._clock() >= expires_at:
                del self._store[key]
                self._misses += 1
                return None

            self._hits += 1
            return value

    def set(self, key: str, value: Any) -> None:
        """Insert or update an entry, evicting the oldest entry if full."""
        with self._lock:
            if not self.enabled:
                return

            now = self._clock()
            expires_at = now + self._ttl_sec

            if key in self._store:
                self._store[key] = (expires_at, value)
                self._store.move_to_end(key)
                return

            if len(self._store) >= self._max_size:
                self._purge_expired_locked(now)
            while len(self._store) >= self._max_size:
                self._store.popitem(last=False)

            self._store[key] = (expires_at, value)

    def clear(self) -> None:
        """Clear all entries and reset hit/miss counters."""
        with self._lock:
            self._store.clear()
            self._hits = 0
            self._misses = 0

    def stats(self) -> dict[str, int | float]:
        """Return live cache statistics snapshot."""
        with self._lock:
            self._purge_expired_locked(self._clock())
            total = self._hits + self._misses
            hit_rate = round(self._hits / total, 4) if total > 0 else 0.0
            return {
                "entries": len(self._store),
                "hits": self._hits,
                "misses": self._misses,
                "hit_rate": hit_rate,
                "ttl_sec": self._ttl_sec,
                "max_size": self._max_size,
            }
