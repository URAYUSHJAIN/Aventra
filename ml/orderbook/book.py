"""Level 2 order book kept from exchange messages, and Binance's snapshot + update synchronisation.

Exchange messages are untrusted: every number is checked, and anything unreadable raises BadMessage, which ends the capture.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

BID, ASK = "bid", "ask"
MAX_LEVELS = 100_000          # per side
MAX_NUMBER = 1e15
MIN_PRICE, MAX_PRICE = 1e-12, 1e12
MAX_MID_CHANGE = 2.0           # a mid price beyond this multiple of the first one is a broken feed, not a market move


class BadMessage(ValueError):
    """A message that cannot be trusted. The text is safe to show."""


class SequenceGap(Exception):
    """Updates are missing, so the book can no longer be trusted."""


@dataclass(frozen=True)
class Depth:
    time_us: int
    changes: tuple[tuple[str, float, float], ...]      # (side, price, new size; 0 = level removed)
    first_id: int | None = None
    last_id: int | None = None


@dataclass(frozen=True)
class Trade:
    time_us: int
    side: str                                          # the side of the book that was hit
    price: float
    size: float


@dataclass(frozen=True)
class Snapshot:
    bids: tuple[tuple[float, float], ...]
    asks: tuple[tuple[float, float], ...]
    last_id: int | None = None
    depth_limit: int | None = None                     # levels asked for; a shorter side is complete


def number(value, *, allow_zero: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (str, int, float)) or len(str(value)) > 40:
        raise BadMessage("The exchange sent a number that could not be read.")
    try:
        result = float(value)
    except ValueError as error:
        raise BadMessage("The exchange sent a number that could not be read.") from error
    if not math.isfinite(result) or result < 0 or result > MAX_NUMBER or (result == 0 and not allow_zero):
        raise BadMessage("The exchange sent a number outside the valid range.")
    return result


def price(value) -> float:
    result = number(value)
    if not MIN_PRICE <= result <= MAX_PRICE:
        raise BadMessage("The exchange sent a price outside the valid range.")
    return result


def whole(value) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value < 2 ** 63:
        raise BadMessage("The exchange sent an invalid sequence number or time.")
    return value


def levels(raw, *, allow_zero: bool = True) -> tuple[tuple[float, float], ...]:
    if not isinstance(raw, list) or len(raw) > MAX_LEVELS:
        raise BadMessage("The exchange sent an invalid list of price levels.")
    result = []
    for row in raw:
        if not isinstance(row, list) or len(row) < 2:
            raise BadMessage("The exchange sent an invalid price level.")
        result.append((price(row[0]), number(row[1], allow_zero=allow_zero)))
    return tuple(result)


class OrderBook:
    def __init__(self, snapshot: Snapshot):
        self._first_mid: float | None = None
        self.sides = {BID: {p: q for p, q in snapshot.bids if q > 0}, ASK: {p: q for p, q in snapshot.asks if q > 0}}
        self.check()
        full = lambda rows: snapshot.depth_limit is None or len(rows) < snapshot.depth_limit   # noqa: E731
        self.known_low = 0.0 if full(snapshot.bids) else min(self.sides[BID])
        self.known_high = math.inf if full(snapshot.asks) else max(self.sides[ASK])
        self._seen_beyond: set[tuple[str, float]] = set()          # levels outside the snapshot whose size an update has told us

    def check(self) -> None:
        bids, asks = self.sides[BID], self.sides[ASK]
        if not bids or not asks:
            raise BadMessage("One side of the order book is empty.")
        if len(bids) > MAX_LEVELS or len(asks) > MAX_LEVELS:
            raise BadMessage("The order book is larger than expected.")
        self.best_bid, self.best_ask = max(bids), min(asks)
        if self.best_bid >= self.best_ask:
            raise BadMessage("The order book is crossed, so an update must be missing.")
        self._first_mid = self._first_mid or self.mid
        if not 1 / MAX_MID_CHANGE <= self.mid / self._first_mid <= MAX_MID_CHANGE:
            raise BadMessage("The exchange sent an implausible price.")

    @property
    def mid(self) -> float:
        return (self.best_bid + self.best_ask) / 2

    @property
    def spread_bps(self) -> float:
        return (self.best_ask - self.best_bid) / self.mid * 1e4

    def band(self, bps: float) -> dict[str, list[tuple[float, float]]]:
        """Levels within `bps` of the mid price, per side."""
        low, high = self.mid * (1 - bps / 1e4), self.mid * (1 + bps / 1e4)
        return {BID: [(p, q) for p, q in self.sides[BID].items() if p >= low], ASK: [(p, q) for p, q in self.sides[ASK].items() if p <= high]}

    def covers(self, bps: float) -> bool:
        """False when the band reaches beyond the levels of the snapshot: its depth would then be understated."""
        return self.known_low <= self.mid * (1 - bps / 1e4) and self.known_high >= self.mid * (1 + bps / 1e4)

    def imbalance(self, bps: float) -> float | None:
        if not self.covers(bps):
            return None
        band = self.band(bps)
        bid, ask = (sum(p * q for p, q in band[side]) for side in (BID, ASK))
        return (bid - ask) / (bid + ask) if bid + ask > 0 else None

    def _old_size(self, side: str, level: float) -> float | None:
        """Size before an update; None for the first sight of a level that the snapshot did not reach."""
        size = self.sides[side].get(level)
        if size is not None:
            return size
        if self.known_low <= level <= self.known_high or (side, level) in self._seen_beyond:
            return 0.0
        return None

    def apply(self, changes) -> list[tuple[str, float, float | None, float]]:
        """Apply one update. Returns (side, price, old size, new size) for every quoted level; an unknown old size is None."""
        done = []
        for side, level, size in changes:
            book, old = self.sides[side], self._old_size(side, level)
            done.append((side, level, old, size))
            if old is None:
                self._seen_beyond.add((side, level))
            if size == 0:
                book.pop(level, None)
            else:
                book[level] = size
        self.check()
        return done


class BinanceSync:
    """Binance's documented rule: drop updates the snapshot already contains, start at the update that covers lastUpdateId + 1,
    then require every update to continue the previous one."""

    def __init__(self, snapshot_id: int):
        self.last_id = snapshot_id
        self.synced = False

    def accept(self, update: Depth) -> bool:
        """True: apply it. False: older than the snapshot. SequenceGap: updates are missing."""
        if update.first_id > update.last_id:
            raise BadMessage("The exchange sent an invalid update range.")
        if not self.synced:
            if update.last_id <= self.last_id:
                return False
            if update.first_id > self.last_id + 1:
                raise SequenceGap
        elif update.first_id != self.last_id + 1:
            raise SequenceGap
        self.synced, self.last_id = True, update.last_id
        return True
