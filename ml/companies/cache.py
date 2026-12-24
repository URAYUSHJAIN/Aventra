"""Database cache of GLEIF answers. A stale copy is served, and marked, only when GLEIF cannot be reached."""
from __future__ import annotations

import hashlib
import logging
from datetime import timedelta
from typing import Callable

from sqlalchemy import delete, select

from ml import config
from ml.data import db, store
from ml.providers.base import ProviderError

logger = logging.getLogger(__name__)


def _column(key: str) -> str:
    """Fits the 200 characters of the column; PostgreSQL refuses longer values."""
    return key if len(key) <= 200 else f"{key[:120]}#{hashlib.sha256(key.encode()).hexdigest()}"


def read(key: str) -> tuple[dict, object] | None:
    with db.get_engine().connect() as conn:
        row = conn.execute(select(db.company_cache.c.payload, db.company_cache.c.fetched_at).where(db.company_cache.c.cache_key == _column(key))).first()
    return (row.payload, store.utc(row.fetched_at)) if row else None


def write(key: str, payload: dict):
    stamp = store.now_utc()
    with store.begin() as conn:
        store._upsert(conn, db.company_cache, [{"cache_key": _column(key), "payload": payload, "fetched_at": stamp}], ["cache_key"])
        conn.execute(delete(db.company_cache).where(db.company_cache.c.fetched_at < stamp - timedelta(days=config.COMPANY_CACHE_KEEP_DAYS)))
    return stamp


def cached(key: str, load: Callable[[], dict | None]) -> dict | None:
    """{payload, fetched_at, stale, stale_reason}, or None when `load` says that the thing does not exist."""
    held = read(key)
    if held and store.now_utc() - held[1] < timedelta(days=config.COMPANY_CACHE_DAYS):
        return {"payload": held[0], "fetched_at": store.iso(held[1]), "stale": False, "stale_reason": None}
    try:
        payload = load()
    except ProviderError as error:
        if not held:
            raise
        logger.warning("GLEIF unavailable, serving the stored copy of %s: %s", key, error)
        return {"payload": held[0], "fetched_at": store.iso(held[1]), "stale": True, "stale_reason": error.code}
    if payload is None:
        return None
    return {"payload": payload, "fetched_at": store.iso(write(key, payload)), "stale": False, "stale_reason": None}
