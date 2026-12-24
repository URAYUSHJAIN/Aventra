"""Pattern indicators on Level 2 data. They describe shapes in the quotes ("patterns like ..."), never intent: ordinary market making
produces the same shapes. Level 2 has no order IDs, so "a quote" here means the growth of one price level in one update.
"""
from __future__ import annotations

import itertools
import statistics
from collections import deque
from dataclasses import dataclass

from ml import config
from ml.orderbook.book import ASK, BID, OrderBook
from ml.orderbook.metrics import amount_z, count_z

CAPTION = "Patterns like these also come from ordinary market making. This is not evidence of manipulation."
LABELS = {"spoofing_like": "Large quote withdrawn unfilled", "layering_like": "Several quotes withdrawn together",
          "quote_stuffing_like": "Burst of quote updates without trades"}
NOT_SEEN = "No matching pattern in this capture."
SETTLE_US = 500_000            # trades arrive on their own stream: wait this long before calling a quote unfilled
MIN_LEVELS = 5                 # fewer quoted levels in the band give no usable median
MAX_WATCHED = 5_000
MIN_JUDGED = 0.5               # share of updates with a usable median below which "not seen" would be an empty claim
NO_DATA = "No complete second of order-book data."
TOO_FEW = "Too few quoted prices near the best price to tell what a large quote is."


@dataclass
class Quote:
    side: str
    price: float
    size: float                # growth of the level
    base: float                # size before the growth
    placed_us: int
    distance_bps: float
    spoof_size: bool           # large enough for the spoofing-like rule; every watched quote is large enough for the layering-like one
    traded: float = 0.0
    withdrawn_us: int | None = None

    def example(self) -> dict:
        return {"side": self.side, "price": self.price, "size": round(self.size, 8), "seconds_alive": round((self.withdrawn_us - self.placed_us) / 1e6, 1),
                "distance_bps": round(self.distance_bps, 1)}


class QuoteWatch:
    """Follows large quotes from the update that placed them until they are withdrawn, traded or too old."""

    def __init__(self):
        self.live: dict[tuple[str, float], Quote] = {}
        self.settling: list[Quote] = []
        self.withdrawn: list[Quote] = []
        self.updates = self.judged = 0

    def typical(self, book: OrderBook) -> tuple[float, dict[str, float]] | None:
        """(median level size, depth per side) in the band, taken before an update is applied.
        None when the band has too few levels or reaches beyond the snapshot."""
        if not book.covers(config.ORDERBOOK_BAND_BPS):
            return None
        band = book.band(config.ORDERBOOK_BAND_BPS)
        sizes = [q for rows in band.values() for _, q in rows]
        if len(sizes) < MIN_LEVELS:
            return None
        return statistics.median(sizes), {side: sum(q for _, q in band[side]) for side in (BID, ASK)}

    def update(self, time_us: int, applied, book: OrderBook, typical) -> None:
        self.settle(time_us)
        self.updates, self.judged = self.updates + 1, self.judged + (typical is not None)
        limit_us = config.ORDERBOOK_WITHDRAWN_SECONDS * 1e6
        for side, price, old, new in applied:
            key = (side, price)
            quote = self.live.get(key)
            if quote and time_us - quote.placed_us > limit_us:
                del self.live[key]
                quote = None
            if quote:
                if new <= quote.base + (1 - config.ORDERBOOK_WITHDRAWN_SHARE) * quote.size:
                    quote.withdrawn_us = time_us
                    self.settling.append(self.live.pop(key))
                continue
            if typical is None or old is None or new <= old or len(self.live) >= MAX_WATCHED:
                continue
            growth, (median, depth) = new - old, typical
            touch = book.best_bid if side == BID else book.best_ask
            distance = abs(price / touch - 1) * 1e4
            in_band = abs(price / book.mid - 1) * 1e4 <= config.ORDERBOOK_BAND_BPS
            if not in_band or distance < config.ORDERBOOK_MIN_TOUCH_BPS:
                continue
            if growth >= config.ORDERBOOK_LAYER_MULTIPLE * median and growth >= config.ORDERBOOK_LAYER_DEPTH_SHARE * depth[side]:
                spoof = growth >= config.ORDERBOOK_SPOOF_MULTIPLE * median and growth >= config.ORDERBOOK_SPOOF_DEPTH_SHARE * depth[side]
                self.live[key] = Quote(side, price, growth, old, time_us, distance, spoof)

    def trade(self, side: str, price: float, size: float) -> None:
        for quote in [self.live.get((side, price)), *(q for q in self.settling if (q.side, q.price) == (side, price))]:
            if quote:
                quote.traded += size

    def settle(self, time_us: float) -> None:
        ready = [q for q in self.settling if time_us - q.withdrawn_us >= SETTLE_US]
        if ready:
            self.settling = [q for q in self.settling if time_us - q.withdrawn_us < SETTLE_US]
            self.withdrawn += [q for q in ready if q.traded <= config.ORDERBOOK_FILLED_SHARE * q.size]

    @property
    def usable(self) -> bool:
        return self.updates > 0 and self.judged >= MIN_JUDGED * self.updates

    def layers(self) -> list[list[Quote]]:
        """Groups on one side that were alive together and withdrawn within one second of each other, whichever quote the second starts at.
        A quote belongs to one group at most."""
        groups = []
        for side in (BID, ASK):
            quotes = deque(sorted((q for q in self.withdrawn if q.side == side), key=lambda q: q.withdrawn_us))
            while quotes:
                first = quotes[0]
                end = first.withdrawn_us + config.ORDERBOOK_LAYER_SECONDS * 1e6
                group = [q for q in itertools.takewhile(lambda q: q.withdrawn_us <= end, quotes) if q.placed_us < first.withdrawn_us]
                if len({q.price for q in group}) >= config.ORDERBOOK_LAYER_MIN_QUOTES:
                    groups.append(group)
                    taken = {id(q) for q in group}
                    quotes = deque(q for q in quotes if id(q) not in taken)
                else:
                    quotes.popleft()
        return groups


def _result(name: str, state: str, count: int = 0, detail: str = NOT_SEEN, examples: list | None = None) -> dict:
    return {"name": name, "label": LABELS[name], "state": state, "count": count, "detail": detail, "examples": examples or []}


def not_evaluated(reason: str) -> list[dict]:
    return [_result(name, "not_evaluated", detail=reason) for name in LABELS]


def _nothing(name: str, watch: QuoteWatch) -> dict:
    return _result(name, "not_seen") if watch.usable else _result(name, "not_evaluated", detail=TOO_FEW)


def stuffing(series: list[dict]) -> dict:
    name, need = "quote_stuffing_like", config.ORDERBOOK_SECOND_MIN + config.ORDERBOOK_STUFFING_SECONDS
    if len(series) < need:
        return _result(name, "not_evaluated", detail=f"Needs {need} seconds of capture.")
    updates = count_z([p["updates"] for p in series])
    traded = amount_z([p["traded"][BID] + p["traded"][ASK] for p in series])
    runs, run = [], []
    for i in range(len(series) + 1):
        if i < len(series) and updates[i] >= config.ORDERBOOK_STUFFING_Z and traded[i] < config.ORDERBOOK_STUFFING_TRADED_Z:   # NaN is never >=
            run.append(series[i])
            continue
        if len(run) >= config.ORDERBOOK_STUFFING_SECONDS:
            runs.append(run)
        run = []
    if not runs:
        return _result(name, "not_seen")
    longest = max(runs, key=len)
    return _result(name, "pattern_seen", len(runs), f"Seconds {longest[0]['t']} to {longest[-1]['t']}: up to {max(p['updates'] for p in longest):,} quote updates "
                   "per second, far above the seconds before, without a rise in trading.")


def evaluate(watch: QuoteWatch, series: list[dict]) -> list[dict]:
    if not series:
        return not_evaluated(NO_DATA)
    large = sorted((q for q in watch.withdrawn if q.spoof_size), key=lambda q: -q.size * q.price)
    groups = watch.layers()
    spoofing = _nothing("spoofing_like", watch) if not large else _result(
        "spoofing_like", "pattern_seen", len(large),
        f"{len(large)} large quote{'s' if len(large) > 1 else ''} away from the best price withdrawn within {config.ORDERBOOK_WITHDRAWN_SECONDS:g} seconds, almost unfilled.",
        [q.example() for q in large[:5]])
    layering = _nothing("layering_like", watch) if not groups else _result(
        "layering_like", "pattern_seen", len(groups),
        f"{len(groups)} time{'s' if len(groups) > 1 else ''}, {config.ORDERBOOK_LAYER_MIN_QUOTES} or more quotes on one side were withdrawn within {config.ORDERBOOK_LAYER_SECONDS:g} second.",
        [q.example() for q in max(groups, key=len)[:5]])
    return [spoofing, layering, stuffing(series)]
