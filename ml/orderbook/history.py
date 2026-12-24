"""Stored capture summaries (table orderbook_captures): derived figures only, never raw books or trades."""
from __future__ import annotations

from sqlalchemy import and_, func, insert, select

from ml import config
from ml.data import db, store


def _comparable(instrument_id: str):
    table = db.orderbook_captures.c
    return and_(table.instrument_id == instrument_id, table.mode == "stream", table.status == "done")


def summaries(instrument_id: str) -> list[dict]:
    """The latest complete stream captures of the instrument, oldest first."""
    table = db.orderbook_captures.c
    with db.get_engine().connect() as conn:
        rows = conn.execute(select(table.summary).where(_comparable(instrument_id)).order_by(table.started_at.desc()).limit(config.ORDERBOOK_KEEP)).scalars().all()
    return [row for row in reversed(rows) if isinstance(row, dict)]


def count(instrument_id: str) -> int:
    with db.get_engine().connect() as conn:
        return min(int(conn.execute(select(func.count()).select_from(db.orderbook_captures).where(_comparable(instrument_id))).scalar() or 0), config.ORDERBOOK_KEEP)


def save(row: dict) -> None:
    with store.begin() as conn:
        conn.execute(insert(db.orderbook_captures).values(**row))
