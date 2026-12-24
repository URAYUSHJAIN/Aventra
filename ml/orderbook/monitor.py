"""Runs bounded order-book captures on background threads and keeps their state in memory.

One process only: a second API process would not see these captures (the deployment runs one gunicorn worker). Every capture ends
at its time, message or byte limit, on an error, or when `shutdown` is called. There is no reconnect.
"""
from __future__ import annotations

import logging
import math
import secrets
import statistics
import threading
import time
from collections import OrderedDict
from datetime import datetime, timezone

from ml import config
from ml.data import store
from ml.orderbook import history, indicators, stream
from ml.orderbook.book import BadMessage, BinanceSync, Depth, OrderBook, SequenceGap, Snapshot, Trade
from ml.orderbook.metrics import Seconds, compare, notional
from ml.providers.base import ProviderError

logger = logging.getLogger(__name__)
ATTRIBUTION = {"binance": "Market data: Binance public market data (non-commercial use)",
               "coinbase": "Market data: Coinbase Exchange (local use only; display terms not verified)"}
POLL_SECONDS = 0.25                       # longest wait for a message, so that a stop request is noticed quickly
LATE_SECONDS = 0.5                        # a second is closed only when something newer than its end plus this has arrived
SYNC_SECONDS = 10.0                       # longest wait for usable data after connecting
SNAPSHOT_TRIES = 3
SILENT_SECONDS = 15.0                     # neither a message nor an answer to a ping for this long: the connection is dead
PING_SECONDS = 1.0                        # shortest time between pings on a quiet stream
CLOCK_SLACK_SECONDS = 5.0                 # exchange time may run this far ahead of the time that passed here; more is a broken feed
UPDATE_US = 100_000                       # one update covers the 100 ms before its time
clock = time.monotonic                    # time as the capture thread sees it (tests replace it)
SAMPLED = "Only sampled snapshots are available, so single quote updates cannot be seen."
GAP = "Order-book updates were missing, so the capture stopped at the last complete second."


class Unsupported(Exception):
    pass


class CaptureRefused(Exception):
    def __init__(self, code: str, message: str, retry_after: float):
        super().__init__(message)
        self.code, self.retry_after = code, max(1, math.ceil(retry_after))


class Stopped(Exception):
    """The capture cannot continue. The text is shown as its `reason`."""


def venue_for(instrument: dict) -> dict:
    """{venue, symbol, mode} of the instrument's own exchange. Raises Unsupported with a sentence for the user."""
    if not config.orderbook_enabled():
        raise Unsupported("The order-book monitor is switched off on this server.")
    exchange = instrument.get("exchange")
    if instrument.get("asset_class") != "crypto" or exchange not in {"BINANCE", "COINBASE"}:
        raise Unsupported("Live order-book data is available only for crypto pairs listed on Binance.")
    venue = exchange.lower()
    if venue == "coinbase" and not config.orderbook_coinbase_enabled():
        raise Unsupported("Coinbase order-book data is switched off because its display terms were not verified. Binance pairs are available.")
    symbol = next((m["provider_symbol"] for m in instrument.get("providers") or [] if m["provider"] == venue), instrument.get("symbol"))
    if not isinstance(symbol, str) or not stream.SYMBOLS[venue].match(symbol):
        raise Unsupported("This pair has no symbol that the order-book stream accepts.")
    if venue == "coinbase" and not stream.available():
        raise Unsupported("Coinbase order-book data needs the 'websockets' package, which is not installed on this server.")
    return {"venue": venue, "symbol": symbol, "mode": "stream" if stream.available() else "sampled_snapshots"}


class Session:
    """Turns exchange messages into figures and indicators. No network, so recorded and simulated messages take the same path."""

    def __init__(self, venue: str, symbol: str, seconds: int):
        self.venue, self.seconds = venue, seconds
        self.decode = lambda raw: stream.DECODERS[venue](raw, symbol)
        self.sync: BinanceSync | None = None
        self.book: OrderBook | None = None
        self.data: Seconds | None = None
        self.watch = indicators.QuoteWatch()
        self.newest = -math.inf                       # latest event, in seconds from the start of the capture
        self.early: list[Trade] = []                  # trades that arrived before the first update

    def load(self, snapshot: Snapshot) -> None:
        self.book = OrderBook(snapshot)
        self.sync = BinanceSync(snapshot.last_id) if snapshot.last_id is not None else None

    @property
    def finished(self) -> bool:
        return self.data is not None and self.data.complete

    @property
    def series(self) -> list[dict]:
        return self.data.series if self.data else []

    def feed(self, event, now_us: float = math.inf) -> bool:
        """Process one decoded message. True when a second was completed. Raises BadMessage or SequenceGap.

        `now_us` is the exchange time that can have been reached by the clock here. No second is closed before it has really passed."""
        if isinstance(event, Snapshot):
            if self.book is None:
                self.load(event)
            return False
        if event is None or self.book is None:
            return False
        if event.time_us > now_us + CLOCK_SLACK_SECONDS * 1e6:
            raise BadMessage("The exchange sent an implausible time.")
        is_depth = isinstance(event, Depth)
        if is_depth and self.sync and not self.sync.accept(event):
            return False
        if self.data is None:
            if not is_depth:
                self.early.append(event)
                return False
            self.data = Seconds(self.book, event.time_us - UPDATE_US, self.seconds)     # time zero = where the first update applied begins
        offset = self.data.offset(event.time_us)
        if offset < self.newest - CLOCK_SLACK_SECONDS:
            raise BadMessage("The exchange sent an implausible time.")
        self.newest = max(self.newest, offset)
        if is_depth:
            typical = self.watch.typical(self.book)
            applied = self.data.depth(event)
            if offset < self.seconds:
                self.watch.update(event.time_us, applied, self.book, typical)
            for trade in self.early:
                self._trade(trade)
            self.early.clear()
        else:
            self._trade(event)
        return self._advance(self.newest - LATE_SECONDS, now_us)

    def _trade(self, trade: Trade) -> None:
        self.data.trade(trade)
        if trade.time_us >= self.data.start_us:
            self.watch.settle(trade.time_us)
            self.watch.trade(trade.side, trade.price, trade.size)

    def _advance(self, offset: float, now_us: float) -> bool:
        return self.data.advance(min(offset, self.data.offset(now_us)))

    def quiet_until(self, time_us: float) -> bool:
        """Close quiet seconds: the exchange has confirmed that everything up to `time_us` was received."""
        return self._advance(self.data.offset(time_us) - LATE_SECONDS, time_us) if self.data else False

    def indicators(self) -> list[dict]:
        return indicators.evaluate(self.watch, self.series)

    def summary(self) -> dict | None:
        return self.data.summary() if self.data else None


class Capture:
    def __init__(self, instrument_id: str, venue: str, symbol: str, mode: str, seconds: int):
        self.lock = threading.Lock()
        self.capture_id = f"OB-{secrets.token_hex(6)}"
        self.instrument_id, self.venue, self.symbol, self.mode, self.seconds = instrument_id, venue, symbol, mode, seconds
        self.started_at = datetime.now(timezone.utc)
        self.created = time.monotonic()
        self.status, self.reason, self.summary = "running", None, None
        self.gap_check = "ok" if venue == "binance" and mode == "stream" else "not_available"
        self.messages, self.bytes = 0, 0
        self.live_since: float | None = None          # local time at which second 1 began
        self.elapsed: float | None = None             # set when finished
        self.series: list[dict] = []
        self.latest: dict | None = None
        self.indicators = indicators.evaluate(indicators.QuoteWatch(), []) if mode == "stream" else indicators.not_evaluated(SAMPLED)

    def publish(self, **values) -> None:
        with self.lock:
            for name, value in values.items():
                setattr(self, name, value)

    def count(self, size: int) -> None:
        with self.lock:
            self.messages, self.bytes = self.messages + 1, self.bytes + size

    def seconds_left(self) -> float:
        return self.seconds if self.live_since is None else self.seconds - (clock() - self.live_since)

    def view(self) -> dict:
        """The Capture object of the API contract."""
        with self.lock:
            elapsed = self.elapsed if self.elapsed is not None else max(0.0, min(self.seconds, clock() - self.live_since)) if self.live_since else 0.0
            return {
                "capture_id": self.capture_id, "instrument_id": self.instrument_id, "venue": self.venue, "symbol": self.symbol,
                "status": self.status, "reason": self.reason, "mode": self.mode, "simulation": False,
                "started_at": self.started_at.isoformat(timespec="microseconds").replace("+00:00", "Z"),
                "seconds": self.seconds, "elapsed": round(elapsed, 1), "messages": self.messages, "gap_check": self.gap_check,
                "band_bps": config.ORDERBOOK_BAND_BPS, "latest": self.latest, "series": list(self.series), "summary": self.summary,
                "indicators": self.indicators, "caption": indicators.CAPTION, "attribution": ATTRIBUTION[self.venue],
            }


class Monitor:
    def __init__(self):
        self._lock = threading.Lock()
        self._captures: OrderedDict[str, Capture] = OrderedDict()
        self._active: dict[str, tuple[Capture, threading.Thread]] = {}
        self._ended: dict[str, float] = {}
        self._stop = threading.Event()
        self._writing = threading.Lock()              # held while a capture writes to the database
        self._closed = False                          # after shutdown nothing may be written any more

    # ------------------------------------------------------------ requests
    def start(self, instrument: dict, seconds: int) -> Capture:
        """Start a capture, or join the one that is running for this instrument. Raises Unsupported or CaptureRefused."""
        where, iid = venue_for(instrument), instrument["instrument_id"]
        with self._lock:
            if iid in self._active:
                return self._active[iid][0]
            now = time.monotonic()
            self._ended = {key: at for key, at in self._ended.items() if now - at < config.ORDERBOOK_COOLDOWN_SECONDS}
            if self._stop.is_set():
                raise CaptureRefused("CAPTURE_BUSY", "The server is shutting down.", config.ORDERBOOK_COOLDOWN_SECONDS)
            if iid in self._ended:
                raise CaptureRefused("CAPTURE_COOLDOWN", "This instrument was captured a moment ago. Please wait before starting again.",
                                     config.ORDERBOOK_COOLDOWN_SECONDS - (now - self._ended[iid]))
            if len(self._active) >= config.ORDERBOOK_MAX_CAPTURES:
                raise CaptureRefused("CAPTURE_BUSY", "Other order-book captures are running. Please try again shortly.",
                                     min(capture.seconds - (now - capture.created) for capture, _ in self._active.values()))
            capture = Capture(iid, where["venue"], where["symbol"], where["mode"], seconds)
            thread = threading.Thread(target=self._run, args=(capture,), name=f"orderbook-{capture.capture_id}", daemon=True)
            self._active[iid] = (capture, thread)
            self._captures[capture.capture_id] = capture
            for old in [key for key, c in self._captures.items() if c.status != "running"][:max(0, len(self._captures) - config.ORDERBOOK_KEEP)]:
                del self._captures[old]
            try:
                thread.start()
            except RuntimeError:                      # no thread available
                del self._active[iid], self._captures[capture.capture_id]
                raise CaptureRefused("CAPTURE_BUSY", "The server cannot start another capture now.", config.ORDERBOOK_COOLDOWN_SECONDS) from None
            return capture

    def get(self, capture_id: str) -> Capture | None:
        with self._lock:
            return self._captures.get(capture_id)

    def active(self, instrument_id: str) -> Capture | None:
        with self._lock:
            entry = self._active.get(instrument_id)
            return entry[0] if entry else None

    def last(self, instrument_id: str) -> Capture | None:
        """The latest finished capture that is still in memory."""
        with self._lock:
            return next((c for c in reversed(self._captures.values()) if c.instrument_id == instrument_id and c.status != "running"), None)

    def shutdown(self, timeout: float = 5.0) -> None:
        """Stop every capture and wait for its thread. A thread that is still blocked in a network call afterwards can no longer write
        to the database."""
        self._stop.set()
        with self._lock:
            threads = [thread for _, thread in self._active.values()]
        deadline = time.monotonic() + timeout
        for thread in threads:
            thread.join(max(0.0, deadline - time.monotonic()))
        with self._writing:
            self._closed = True

    # ------------------------------------------------------------ capture thread
    def _run(self, capture: Capture) -> None:
        began, result = time.perf_counter(), ("failed", "The capture stopped because of an internal error.", None)
        try:
            result = self._stream(capture) if capture.mode == "stream" else self._sample(capture)
        except Exception:
            logger.exception("Order-book capture %s failed", capture.capture_id)
        final = {"status": "failed", "reason": "The capture stopped because of an internal error.",
                 "indicators": indicators.not_evaluated("The capture failed.")}
        try:
            final = self._finish(capture, *result, latency_ms=round((time.perf_counter() - began) * 1000, 1))
        except Exception:
            logger.exception("Order-book capture %s could not be completed", capture.capture_id)
        finally:
            with self._lock:                          # one step, so that no request can join a finished capture
                capture.publish(**final)
                self._active.pop(capture.instrument_id, None)
                self._ended[capture.instrument_id] = time.monotonic()

    def _finish(self, capture: Capture, status: str, reason: str | None, summary: dict | None, latency_ms: float) -> dict:
        """Store the summary, log the capture and return its final fields."""
        if summary is None:
            status, reason = "failed", reason or "No complete second of order-book data was received."
        else:
            baseline = compare(summary, [])           # sampled captures have nothing to be compared with
            try:
                baseline = self._store(capture, status, summary) or baseline
            except Exception:                         # the capture itself is good: show it without a baseline
                logger.exception("Order-book summary %s could not be stored", capture.capture_id)
            summary = {**summary, "baseline": baseline}
        try:
            with self._writing:
                if not self._closed:
                    store.record_provider_call(stream.PROVIDER if capture.venue == "binance" else "coinbase_orderbook", f"capture:{capture.mode}",
                                               "ok" if status == "done" else "error", None, latency_ms, reason)
        except Exception:
            logger.debug("provider_calls logging failed", exc_info=True)
        elapsed = max(0.0, min(float(capture.seconds), clock() - capture.live_since)) if capture.live_since else 0.0
        final = {"status": status, "reason": reason, "summary": summary, "elapsed": elapsed}
        return {**final, "indicators": indicators.not_evaluated(indicators.NO_DATA)} if status == "failed" and capture.mode == "stream" else final

    def _store(self, capture: Capture, status: str, summary: dict) -> dict | None:
        """Save the derived summary and compare it with the earlier ones. None when there is nothing to compare."""
        with self._writing:
            if self._closed:
                return None
            baseline = compare(summary, history.summaries(capture.instrument_id)) if capture.mode == "stream" else None
            history.save({"capture_id": capture.capture_id, "instrument_id": capture.instrument_id, "venue": capture.venue, "symbol": capture.symbol,
                          "mode": capture.mode, "status": status, "started_at": capture.started_at, "seconds": capture.seconds,
                          "messages": capture.messages, "summary": summary})
            return baseline

    def _check(self, capture: Capture) -> None:
        if self._stop.is_set():
            raise Stopped("The server is shutting down.")
        if capture.messages >= config.ORDERBOOK_MAX_MESSAGES or capture.bytes >= config.ORDERBOOK_MAX_BYTES:
            raise Stopped("The capture reached its data limit before the chosen time.")
        if capture.seconds_left() < -5:
            raise Stopped("The exchange's messages fell behind, so the capture stopped at its time limit.")

    def _stream(self, capture: Capture) -> tuple[str, str | None, dict | None]:
        try:
            socket = stream.connect(capture.venue, capture.symbol)
        except (OSError, TimeoutError, stream.WebSocketException) as error:
            logger.warning("Order-book stream of %s could not be opened: %r", capture.venue, error)
            if capture.venue != "binance":
                return "failed", "The exchange's order-book stream could not be reached.", None
            capture.publish(mode="sampled_snapshots", gap_check="not_available", indicators=indicators.not_evaluated(SAMPLED))
            return self._sample(capture)
        session = Session(capture.venue, capture.symbol, capture.seconds)
        reason = None
        try:
            with socket:
                self._read(capture, session, socket)
        except (Stopped, BadMessage) as stop:
            reason = str(stop)
        except SequenceGap:
            reason = GAP
            capture.publish(gap_check="gap")
        except ProviderError:
            reason = "The order-book snapshot could not be loaded from the exchange."
        except (OSError, TimeoutError, stream.WebSocketException) as error:
            logger.warning("Order-book stream of %s ended: %r", capture.venue, error)
            reason = "The connection to the exchange was lost."
        capture.publish(series=list(session.series), indicators=session.indicators(), latest=session.data and session.data.latest)
        return "done" if reason is None else "partial", reason, session.summary()

    def _read(self, capture: Capture, session: Session, socket) -> None:
        heard = clock()                               # last sign of life: a message or an answered ping
        first: tuple[float, int] | None = None        # (local time, exchange time) of the first event: how the two clocks relate
        ping: tuple[float, threading.Event] | None = None

        def exchange_time(local: float) -> float:
            return first[1] + (local - first[0]) * 1e6 if first else math.inf

        def receive():
            nonlocal heard, first, ping
            self._check(capture)
            answered = ping is not None and ping[1].is_set()       # read before recv: what came before the answer is then already queued
            try:
                raw = socket.recv(timeout=POLL_SECONDS)
            except TimeoutError:
                if answered:                          # really quiet up to the moment the ping was sent
                    heard = max(heard, ping[0])
                    if session.quiet_until(exchange_time(ping[0])):
                        self._publish(capture, session)
                if ping is None or (answered and clock() - ping[0] >= PING_SECONDS):
                    ping = (clock(), socket.ping())
                if clock() - heard > SILENT_SECONDS:
                    raise Stopped("The exchange's stream went silent.") from None
                return None
            heard = clock()
            capture.count(len(raw))
            event = session.decode(raw)
            if first is None and isinstance(event, (Depth, Trade)):
                first = (heard, event.time_us)
            return event

        def feed(event) -> None:
            now_us = exchange_time(clock())
            closed = session.feed(event, now_us)
            if capture.live_since is None and session.data is not None:
                capture.publish(live_since=clock() - max(0.0, session.data.offset(now_us)))
            if closed:
                self._publish(capture, session)

        waiting: list = []                            # updates that arrived before the snapshot
        give_up, tries = time.monotonic() + SYNC_SECONDS, 0
        while session.book is None:
            if time.monotonic() > give_up or tries >= SNAPSHOT_TRIES:
                raise Stopped("The exchange sent no usable order book in time.")
            event = receive()
            if capture.venue == "coinbase":
                feed(event)                           # its first message is the snapshot
                continue
            if event is not None:
                waiting.append(event)
            oldest = next((e for e in waiting if isinstance(e, Depth)), None)
            if oldest is None:
                continue
            snapshot, size = stream.binance_snapshot(capture.symbol)
            capture.count(size)
            if snapshot.last_id + 1 >= oldest.first_id:       # otherwise the snapshot is older than the first update: ask again
                session.load(snapshot)
            else:
                tries += 1
                self._stop.wait(0.5)
        for event in waiting:
            feed(event)
        while not session.finished:
            event = receive()
            if event is not None:
                feed(event)
            elif capture.live_since is None and time.monotonic() > give_up:
                raise Stopped("The exchange sent no order-book updates in time.")

    def _publish(self, capture: Capture, session: Session) -> None:
        capture.publish(series=list(session.series), indicators=session.indicators(), latest=session.data and session.data.latest)

    def _sample(self, capture: Capture) -> tuple[str, str | None, dict | None]:
        """Fallback: one REST snapshot every two seconds and the trades at the end. Changes between snapshots stay unknown (null)."""
        reason, failures, book, first_trade, traded = None, 0, None, None, None
        due = time.monotonic()
        try:
            latest, size = stream.binance_trades(capture.symbol)
            capture.count(size)
            first_trade = latest[-1]["id"] + 1 if latest else None
        except (ProviderError, BadMessage):
            pass                                      # traded amounts stay unknown
        try:
            while capture.live_since is None or capture.seconds_left() > 0:
                self._check(capture)
                try:
                    snapshot, size = stream.binance_snapshot(capture.symbol)
                    book, failures = OrderBook(snapshot), 0
                except (ProviderError, BadMessage):
                    failures += 1
                    if failures >= 2:
                        raise Stopped("The exchange's order book could not be reached.") from None
                else:
                    capture.count(size)
                    if capture.live_since is None:
                        capture.publish(live_since=clock())
                        due = time.monotonic()
                    self._add_sample(capture, book)
                due = max(due + config.ORDERBOOK_SAMPLE_SECONDS, time.monotonic())
                left = capture.seconds_left() if capture.live_since else config.ORDERBOOK_SAMPLE_SECONDS
                if self._stop.wait(max(0.0, min(due - time.monotonic(), left))):
                    raise Stopped("The server is shutting down.")
        except Stopped as stop:
            reason = str(stop)
        if first_trade is not None and capture.series and not self._stop.is_set():
            traded = self._trades_since(capture, first_trade)
        return "done" if reason is None else "partial", reason, self._sample_summary(capture.series, traded)

    @staticmethod
    def _add_sample(capture: Capture, book: OrderBook) -> None:
        imbalance = book.imbalance(config.ORDERBOOK_BAND_BPS)
        unknown = {"bid": None, "ask": None}
        point = {"t": int(clock() - capture.live_since) + 1, "mid": round(book.mid, 10), "spread_bps": round(book.spread_bps, 4),
                 "imbalance": None if imbalance is None else round(imbalance, 3), "updates": None, "quote_volatility_bps": None,
                 "added": unknown, "removed": unknown, "traded": unknown, "updates_z": None}
        latest = {"bid": book.best_bid, "ask": book.best_ask, "spread_bps": point["spread_bps"], "imbalance": point["imbalance"]}
        capture.publish(series=[*capture.series, point], latest=latest)

    def _trades_since(self, capture: Capture, first_id: int) -> float | None:
        """Amount traded since `first_id` within the band of any sampled mid price; None when it cannot be read completely."""
        total, mids = 0.0, [p["mid"] for p in capture.series]
        try:
            for _ in range(5):
                rows, size = stream.binance_trades(capture.symbol, first_id)
                capture.count(size)
                total += sum(row["price"] * row["size"] for row in rows
                             if any(abs(row["price"] / mid - 1) * 1e4 <= config.ORDERBOOK_BAND_BPS for mid in mids))
                if len(rows) < 1000:
                    return total
                first_id = rows[-1]["id"] + 1
        except (ProviderError, BadMessage):
            pass
        return None

    @staticmethod
    def _sample_summary(series: list[dict], traded: float | None) -> dict | None:
        if not series:
            return None
        imbalances = [p["imbalance"] for p in series if p["imbalance"] is not None]
        return {
            "spread_bps_median": round(statistics.median(p["spread_bps"] for p in series), 4),
            "imbalance_mean": round(statistics.fmean(imbalances), 3) if imbalances else None,
            "quote_volatility_bps": None, "updates_per_second": None,
            "traded_notional": None if traded is None else notional(traded), "removed_notional": None,
            "cancelled_notional_estimate": None, "cancel_to_fill_estimate": None, "cancel_share_estimate": None,
            "measured": ["spread", "imbalance"] + (["traded"] if traded is not None else []), "estimated": [],
        }
