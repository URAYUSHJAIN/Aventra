"""Per-second order-book figures and the capture summary.

Measured: spread, imbalance, quote volatility, updates, notional added, removed and traded.
Estimated: cancellations = removed minus traded. This is approximate in both directions: Level 2 data has no order IDs, an add and a
cancel inside one 100 ms update offset each other, and trades arrive on their own stream and cannot be matched to updates exactly.
"""
from __future__ import annotations

import math
import statistics
from collections import deque
from dataclasses import dataclass, field

import numpy as np

from ml import config
from ml.fingerprint.baseline import rolling_robust_baseline
from ml.orderbook.book import ASK, BID, Depth, OrderBook, Trade

SLOTS = 10                      # 100 ms steps per second
BASELINE_FIGURES = ("spread_bps_median", "updates_per_second", "cancel_share_estimate")


def notional(value: float) -> float:
    """Whole units for large amounts; more digits for pairs quoted in BTC and other high-value units."""
    return int(round(value)) if value >= 1000 else round(value, 6)


def sides(values: dict[str, float]) -> dict:
    return {side: notional(values[side]) for side in (BID, ASK)}


def count_z(values: list[float]) -> np.ndarray:
    """Robust z of each second against the seconds before it. The scale is at least sqrt(median), the noise of a random count, so that a
    quiet market does not turn a few updates into an extreme value."""
    result = rolling_robust_baseline(np.asarray(values, dtype=float), config.ORDERBOOK_SECOND_WINDOW, config.ORDERBOOK_SECOND_MIN)
    return (np.asarray(values, dtype=float) - result["median"]) / np.maximum(result["scale"], np.sqrt(np.maximum(result["median"], 1.0)))


def amount_z(values: list[float]) -> np.ndarray:
    """The same for traded amounts, with a scale of at least 10 % of the median."""
    result = rolling_robust_baseline(np.asarray(values, dtype=float), config.ORDERBOOK_SECOND_WINDOW, config.ORDERBOOK_SECOND_MIN)
    return (np.asarray(values, dtype=float) - result["median"]) / np.maximum(result["scale"], 0.1 * result["median"])


@dataclass
class _Second:
    updates: int = 0
    added: dict = field(default_factory=lambda: {BID: 0.0, ASK: 0.0})
    removed: dict = field(default_factory=lambda: {BID: 0.0, ASK: 0.0})
    traded: dict = field(default_factory=lambda: {BID: 0.0, ASK: 0.0})
    mids: dict = field(default_factory=dict)          # 100 ms slot → last mid price in it
    state: dict | None = None                         # the book at the end of the second


class Seconds:
    """Collects events into whole seconds of exchange time, by the time of the event and not of its arrival.

    The caller closes seconds with `advance` once nothing for them can still arrive. A closed second never changes."""

    def __init__(self, book: OrderBook, start_us: int, seconds: int):
        self.book, self.start_us, self.seconds = book, start_us, seconds
        self.series: list[dict] = []
        self.latest: dict | None = None
        self.mid_changes: list[float] = []
        self.totals = {"updates": 0, "added": 0.0, "removed": 0.0, "traded": 0.0}
        self._open: dict[int, _Second] = {}
        self._book_second = 0                         # the second the book is in; the ones before it have their state
        self._last_mid = book.mid
        self._mids = deque([(-math.inf, book.mid)], maxlen=50)          # (time, mid price from then on)

    @property
    def complete(self) -> bool:
        return len(self.series) >= self.seconds

    def offset(self, time_us: float) -> float:
        return (time_us - self.start_us) / 1e6

    def _second(self, offset: float) -> _Second:
        """The second of an event. One that was already closed cannot change: the oldest open second takes the event."""
        return self._open.setdefault(max(int(offset // 1), len(self.series)), _Second())

    def _book_reaches(self, second: int) -> None:
        """The book as it is now is the end state of every second before `second`."""
        while self._book_second < min(second, self.seconds):
            imbalance = self.book.imbalance(config.ORDERBOOK_BAND_BPS)
            self._open.setdefault(self._book_second, _Second()).state = {
                "bid": self.book.best_bid, "ask": self.book.best_ask, "mid": self.book.mid, "spread_bps": round(self.book.spread_bps, 4),
                "imbalance": None if imbalance is None else round(imbalance, 3)}
            self._book_second += 1

    def advance(self, offset: float) -> bool:
        """Close every second that ended before `offset`. True when at least one was closed."""
        target, before = min(int(max(offset, 0.0)), self.seconds) if offset < math.inf else self.seconds, len(self.series)
        if target > before:
            self._book_reaches(target)
        while len(self.series) < target:
            self._close(self._open.pop(len(self.series), None) or _Second())
        return len(self.series) > before

    def _in_band(self, price: float, mid: float) -> bool:
        return abs(price / mid - 1) * 1e4 <= config.ORDERBOOK_BAND_BPS

    def depth(self, event: Depth) -> list[tuple[str, float, float | None, float]]:
        offset, mid = self.offset(event.time_us), self.book.mid
        self._book_reaches(int(max(offset, 0.0)))
        applied = self.book.apply(event.changes)
        self._mids.append((event.time_us, self.book.mid))
        if offset >= self.seconds:                    # after the capture: only the book is kept up to date
            return applied
        second = self._second(offset)
        for side, price, old, new in applied:
            if self._in_band(price, mid):
                second.updates += 1
                if old is not None:                   # the first sight of a level beyond the snapshot is no change we measured
                    (second.added if new > old else second.removed)[side] += abs(new - old) * price
        if second.state is None:
            slot = min(int(max(offset % 1, 0.0) * SLOTS), SLOTS - 1)
            second.mids[max(slot, *second.mids, 0)] = self.book.mid
        return applied

    def trade(self, event: Trade) -> None:
        offset = self.offset(event.time_us)
        if not 0 <= offset < self.seconds:
            return
        # Same mid price as for the update that shows this fill: the one before it, even when that update arrived first.
        mid = next((mid for since, mid in reversed(self._mids) if since < event.time_us), self._mids[0][1])
        if self._in_band(event.price, mid):
            self._second(offset).traded[event.side] += event.price * event.size

    def _close(self, second: _Second) -> None:
        changes = []
        for slot in range(SLOTS):
            mid = second.mids.get(slot, self._last_mid)
            changes.append((mid / self._last_mid - 1) * 1e4)
            self._last_mid = mid
        self.mid_changes += changes
        for name, values in (("added", second.added), ("removed", second.removed), ("traded", second.traded)):
            self.totals[name] += sum(values.values())
        self.totals["updates"] += second.updates
        state = second.state
        z = count_z([p["updates"] for p in self.series] + [second.updates])[-1]
        self.series.append({
            "t": len(self.series) + 1, "mid": round(state["mid"], 10), "spread_bps": state["spread_bps"],
            "imbalance": state["imbalance"], "updates": second.updates,
            "quote_volatility_bps": round(statistics.pstdev(changes), 4),
            "added": sides(second.added), "removed": sides(second.removed), "traded": sides(second.traded),
            "updates_z": round(float(z), 2) if math.isfinite(z) else None,
        })
        self.latest = {key: state[key] for key in ("bid", "ask", "spread_bps", "imbalance")}

    def summary(self) -> dict | None:
        if not self.series:
            return None
        removed, traded = self.totals["removed"], self.totals["traded"]
        cancelled = max(0.0, removed - traded)
        imbalances = [p["imbalance"] for p in self.series if p["imbalance"] is not None]
        return {
            "spread_bps_median": round(statistics.median(p["spread_bps"] for p in self.series), 4),
            "imbalance_mean": round(statistics.fmean(imbalances), 3) if imbalances else None,
            "quote_volatility_bps": round(statistics.pstdev(self.mid_changes), 4),
            "updates_per_second": round(self.totals["updates"] / len(self.series), 1),
            "traded_notional": notional(traded), "removed_notional": notional(removed),
            "cancelled_notional_estimate": notional(cancelled),
            "cancel_to_fill_estimate": round(cancelled / traded, 1) if traded > 0 else None,
            "cancel_share_estimate": round(cancelled / removed, 3) if removed > 0 else None,
            "measured": ["spread", "imbalance", "quote_volatility", "updates", "traded", "added", "removed"],
            "estimated": ["cancelled", "cancel_to_fill", "cancel_share"],
        }


def compare(current: dict, earlier: list[dict]) -> dict:
    """Baseline block: robust z of three figures against earlier captures of the instrument, oldest first."""
    have, need = len(earlier), config.ORDERBOOK_BASELINE_MIN
    if have < need:
        return {"status": "collecting_baseline", "have": have, "need": need, "z": None}
    z = {}
    for name in BASELINE_FIGURES:
        values = [np.nan if row.get(name) is None else float(row[name]) for row in [*earlier, current]]
        result = rolling_robust_baseline(np.asarray(values), config.ORDERBOOK_KEEP, need)
        median, scale = result["median"][-1], result["scale"][-1]
        value = (values[-1] - median) / max(scale, 0.01 * abs(median), 1e-9)       # at least 1 % of the median: the spread is often constant
        z[name] = round(float(value), 2) if math.isfinite(value) else None
    return {"status": "ok", "have": have, "need": need, "z": z}
