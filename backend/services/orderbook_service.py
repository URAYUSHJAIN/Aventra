"""Order-book monitor for the API: one Monitor per process, stopped when the process ends."""
from __future__ import annotations

import atexit
import logging

from ml import config
from ml.orderbook import history
from ml.orderbook.monitor import Monitor, Unsupported, venue_for
from ml.pipelines.intelligence import resolve_instrument

logger = logging.getLogger(__name__)
monitor = Monitor()
atexit.register(lambda: monitor.shutdown())      # looks the monitor up when it runs, so a replaced one is stopped as well


def overview(instrument_id: str) -> dict:
    """What the instrument supports, its baseline progress and its latest capture. Never contacts an exchange."""
    instrument = resolve_instrument(instrument_id)
    limits = {"default_seconds": config.ORDERBOOK_DEFAULT_SECONDS, "max_seconds": config.ORDERBOOK_MAX_SECONDS}
    active, last = monitor.active(instrument_id), monitor.last(instrument_id)
    have, need = history.count(instrument_id), config.ORDERBOOK_BASELINE_MIN
    try:
        where, supported, reason = venue_for(instrument), True, None
    except Unsupported as error:
        where, supported, reason = {"venue": None, "symbol": None, "mode": None}, False, str(error)
    return {"supported": supported, "reason": reason, **where, **limits, "active_capture_id": active.capture_id if active else None,
            "baseline": {"status": "ok" if have >= need else "collecting_baseline", "have": have, "need": need},
            "last_capture": last.view() if last else None}


def start(instrument_id: str, seconds: int) -> dict:
    return monitor.start(resolve_instrument(instrument_id), seconds).view()


def capture(capture_id: str) -> dict | None:
    found = monitor.get(capture_id)
    return found.view() if found else None
