"""In-memory role-safe TTL caches for question embeddings and Output-PEP-verified answers."""
from __future__ import annotations

import os
import re
import threading
import time
from collections import OrderedDict
from typing import Any

_RELATIVE_DATE_RE = re.compile(
    r"\b(?:"
    r"today|yesterday|now|ytd|mtd|month[- ]to[- ]date|"
    r"(?:this|current|last|past|previous)\s+(?:day|week|month|quarter|year)s?|"
    r"(?:last|past|previous|recent)\s+\d+\s+(?:day|week|month|quarter|year)s?|"
    r"last-?month"
    r")\b",
    re.I,
)


def is_cache_enabled() -> bool:
    """Return whether in-memory caches are enabled via CACHE_ENABLED (default true)."""
    return os.getenv("CACHE_ENABLED", "true").strip().lower() not in {"0", "false", "no", "off"}


def normalize_question(question: str) -> str:
    """Normalize a user question for cache key stability."""
    return re.sub(r"\s+", " ", (question or "").strip().lower())


def is_date_dependent_question(question: str) -> bool:
    """Return True if the question contains relative date references that should never be cached."""
    return bool(_RELATIVE_DATE_RE.search(question or ""))


class TTLCache:
    """Thread-safe in-memory LRU+TTL cache."""

    def __init__(self, *, max_entries: int, ttl_seconds: float) -> None:
        self.max_entries = max_entries
        self.ttl_seconds = ttl_seconds
        self._lock = threading.Lock()
        self._data: OrderedDict[Any, tuple[float, Any]] = OrderedDict()

    def get(self, key: Any) -> Any | None:
        if not is_cache_enabled():
            return None
        now = time.monotonic()
        with self._lock:
            entry = self._data.get(key)
            if entry is None:
                return None
            expires_at, value = entry
            if now >= expires_at:
                self._data.pop(key, None)
                return None
            self._data.move_to_end(key)
            return value

    def set(self, key: Any, value: Any) -> None:
        if not is_cache_enabled() or self.max_entries <= 0:
            return
        expires_at = time.monotonic() + self.ttl_seconds
        with self._lock:
            self._data[key] = (expires_at, value)
            self._data.move_to_end(key)
            while len(self._data) > self.max_entries:
                self._data.popitem(last=False)

    def delete(self, key: Any) -> None:
        with self._lock:
            self._data.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()

    def __len__(self) -> int:
        with self._lock:
            return len(self._data)


QUESTION_EMBED_CACHE = TTLCache(max_entries=256, ttl_seconds=600.0)
ANSWER_CACHE = TTLCache(max_entries=128, ttl_seconds=300.0)


def clear_all_caches() -> None:
    """Clear both question-embedding and answer caches."""
    QUESTION_EMBED_CACHE.clear()
    ANSWER_CACHE.clear()
