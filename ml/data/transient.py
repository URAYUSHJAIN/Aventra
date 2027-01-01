"""Series and results that may not be stored (config.UNSTORED_PROVIDERS): kept in the memory of this process only, with an expiry and a size limit."""
from __future__ import annotations

import time
from threading import Lock
from typing import Any

MAX_ITEMS = 60
_items: dict[tuple[str, str], tuple[float, Any]] = {}
_lock = Lock()


def put(kind: str, key: str, value: Any, ttl_seconds: float) -> None:
    with _lock:
        _items.pop((kind, key), None)
        _items[(kind, key)] = (time.monotonic() + ttl_seconds, value)
        for old in [k for k in _items if k[0] == kind][:-MAX_ITEMS]:
            del _items[old]


def get(kind: str, key: str) -> Any:
    with _lock:
        hit = _items.get((kind, key))
        if hit and hit[0] <= time.monotonic():
            del _items[(kind, key)]
            return None
        return hit[1] if hit else None


def values(kind: str) -> list[Any]:
    now = time.monotonic()
    with _lock:
        return [value for (k, _), (expires, value) in _items.items() if k == kind and expires > now]


def clear() -> None:
    with _lock:
        _items.clear()
