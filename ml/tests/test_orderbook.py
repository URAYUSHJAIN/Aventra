"""Order-book monitor: synchronisation, figures, indicators and capture limits. The WebSocket and REST calls are faked (no network)."""
import ast
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from alembic import command
from sqlalchemy import inspect, select

from ml import config
from ml.data import db, migrate
from ml.evaluation import orderbook_simulation as simulation
from ml.orderbook import history, indicators, monitor as monitor_module, stream
from ml.orderbook.book import ASK, BID, BadMessage, BinanceSync, Depth, OrderBook, SequenceGap, Snapshot, Trade
from ml.orderbook.metrics import Seconds, compare, count_z
from ml.orderbook.monitor import CaptureRefused, Monitor, Session, Unsupported, venue_for
from ml.providers import http
from ml.providers.base import ProviderError, ProviderUnavailable

T0 = 1_767_225_600_000_000
BOOK = Snapshot(((100.0, 5.0), (99.99, 5.0), (99.0, 50.0)), ((100.02, 5.0), (100.03, 5.0), (101.0, 50.0)), 10, 1000)


def instrument(iid="CRYPTO:SIM-USDT", exchange="BINANCE", symbol=simulation.SYMBOL, asset_class="crypto"):
    return {"instrument_id": iid, "symbol": symbol, "exchange": exchange, "asset_class": asset_class, "providers": []}


def depth_message(step, first, last, bids=(), asks=()):
    return json.dumps({"stream": "x", "data": {"e": "depthUpdate", "E": T0 + step * 100_000, "s": simulation.SYMBOL, "U": first, "u": last,
                                               "b": [list(r) for r in bids], "a": [list(r) for r in asks]}})


class FakeClock:
    """The monitor's clock. A FakeSocket moves it forward for its own capture thread, so that minutes of messages play at once."""

    def __init__(self):
        self.local = threading.local()

    def __call__(self):
        return time.monotonic() + getattr(self.local, "skew", 0.0)

    def forward(self, seconds):
        self.local.skew = getattr(self.local, "skew", 0.0) + max(0.0, seconds)


CLOCK = FakeClock()


def event_time(raw):
    try:
        data = json.loads(raw)["data"]
        return data["T" if data["e"] == "trade" else "E"] / 1e6
    except (ValueError, KeyError, TypeError):
        return None


class FakeSocket:
    """Plays recorded messages at the pace of their own times, or `(arrival second, message)` pairs. Afterwards it is quiet, or raises `then`.
    Pings are answered at once while the connection lives (`answers`), but never before the messages that are already due."""

    def __init__(self, messages, then=None, hold=None, answers=True):
        times = [event_time(m) for m in messages if isinstance(m, str) and event_time(m)]
        last, self.messages = 0.0, []
        for message in messages:
            if isinstance(message, tuple):
                last, message = message
            elif event_time(message):
                last = max(last, event_time(message) - times[0])
            self.messages.append((last, message))
        self.then, self.hold, self.answers, self.closed, self.started = then, hold, answers, False, None
        arrivals = [at for at, _ in self.messages]           # a gap of more than a second between arrivals is a network stall: no answers either
        self.stalled = next(((a, b) for a, b in zip(arrivals, arrivals[1:]) if b - a > 1), (0.0, 0.0))

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.closed = True

    def ping(self):
        answer, now = threading.Event(), CLOCK() - (self.started or CLOCK())
        if self.answers and not self.stalled[0] < now < self.stalled[1]:
            answer.set()
        return answer

    def recv(self, timeout):
        if self.hold is not None and not self.hold.is_set():
            time.sleep(0.005)
            raise TimeoutError
        self.started = CLOCK() if self.started is None else self.started
        if not self.messages and self.then:
            raise self.then
        wait = self.started + self.messages[0][0] - CLOCK() if self.messages else timeout + 1
        CLOCK.forward(min(wait, timeout))
        if wait > timeout:
            time.sleep(0.0005)
            raise TimeoutError
        return self.messages.pop(0)[1]


class BookTests(unittest.TestCase):
    def test_sync_rules(self):
        sync = BinanceSync(10)
        self.assertFalse(sync.accept(Depth(T0, (), 5, 10)))          # already in the snapshot
        self.assertTrue(sync.accept(Depth(T0, (), 9, 12)))           # covers lastUpdateId + 1
        self.assertTrue(sync.accept(Depth(T0, (), 13, 13)))
        with self.assertRaises(SequenceGap):
            sync.accept(Depth(T0, (), 15, 16))
        with self.assertRaises(SequenceGap):
            BinanceSync(10).accept(Depth(T0, (), 12, 14))            # starts after the snapshot

    def test_book_updates_and_figures(self):
        book = OrderBook(BOOK)
        self.assertEqual(book.apply([(BID, 100.0, 0.0), (ASK, 100.01, 2.0)]), [(BID, 100.0, 5.0, 0.0), (ASK, 100.01, 0.0, 2.0)])
        self.assertEqual((book.best_bid, book.best_ask), (99.99, 100.01))
        self.assertAlmostEqual(book.spread_bps, 0.02 / 100.0 * 1e4)
        bid, ask = 99.99 * 5, 100.01 * 2 + 100.02 * 5 + 100.03 * 5   # the levels at 99 and 101 are outside 10 bp
        self.assertAlmostEqual(book.imbalance(10), (bid - ask) / (bid + ask))

    def test_band_beyond_the_snapshot_has_no_imbalance(self):
        short = Snapshot(((100.0, 5.0), (99.99, 5.0)), ((100.02, 5.0), (100.03, 5.0)), 10, 2)
        self.assertIsNone(OrderBook(short).imbalance(10))

    def test_crossed_or_empty_book_is_rejected(self):
        with self.assertRaises(BadMessage):
            OrderBook(BOOK).apply([(BID, 100.05, 1.0)])
        with self.assertRaises(BadMessage):
            OrderBook(Snapshot((), ((1.0, 1.0),)))


class DecodeTests(unittest.TestCase):
    def test_binance_messages(self):
        event = stream.decode_binance(depth_message(0, 11, 12, [("100.0", "1.5")]), simulation.SYMBOL)
        self.assertEqual(event, Depth(T0, ((BID, 100.0, 1.5),), 11, 12))
        raw = json.dumps({"data": {"e": "trade", "s": "BTCUSDT", "T": T0, "p": "100", "q": "2", "m": True}})
        self.assertEqual(stream.decode_binance(raw, "BTCUSDT"), Trade(T0, BID, 100.0, 2.0))      # the resting order was a bid
        self.assertIsNone(stream.decode_binance('{"result": null, "id": 1}', "BTCUSDT"))

    def test_untrusted_messages_are_rejected(self):
        bad = [b"\x00", "not json", "[1]", '{"data": {"e": []}}', '{"data": {"e": {}}}', depth_message(0, 11, 12, [("1e-320", "1")]), depth_message(0, 11, 12, [("1e15", "1")]), "[" * 100_000, depth_message(0, 11, 12, [("NaN", "1")]), depth_message(0, 11, 12, [("1e999", "1")]),
               depth_message(0, 11, 12, [("-1", "1")]), depth_message(0, 11, 12, [("100",)]), depth_message(0, "11", 12), depth_message(0, True, 12),
               depth_message(0, 11, 12, [({}, "1")]), depth_message(0, 11, 12).replace(simulation.SYMBOL, "OTHER"),
               json.dumps({"data": {"e": "trade", "s": simulation.SYMBOL, "T": T0, "p": "1", "q": "1", "m": "yes"}})]
        for raw in bad:
            with self.subTest(raw=raw[:60]), self.assertRaises(BadMessage):
                stream.decode_binance(raw, simulation.SYMBOL)

    def test_coinbase_messages(self):
        at = "2026-12-23T18:09:55.815334Z"
        snap = stream.decode_coinbase(json.dumps({"type": "snapshot", "product_id": "ETH-USD", "bids": [["10", "1"]], "asks": [["11", "2"]]}), "ETH-USD")
        self.assertEqual((snap.bids, snap.asks, snap.last_id), (((10.0, 1.0),), ((11.0, 2.0),), None))
        update = stream.decode_coinbase(json.dumps({"type": "l2update", "product_id": "ETH-USD", "time": at, "changes": [["sell", "11", "0"]]}), "ETH-USD")
        self.assertEqual(update.changes, ((ASK, 11.0, 0.0),))
        self.assertEqual(update.time_us % 1_000_000, 815334)
        match = stream.decode_coinbase(json.dumps({"type": "match", "product_id": "ETH-USD", "time": at, "side": "buy", "price": "10", "size": "1"}), "ETH-USD")
        self.assertEqual(match.side, BID)
        with self.assertRaises(BadMessage):
            stream.decode_coinbase('{"type": "error"}', "ETH-USD")
        with self.assertRaises(BadMessage):
            stream.decode_coinbase('{"type": []}', "ETH-USD")

    def test_only_permitted_hosts(self):
        self.assertEqual({stream.BINANCE_WS.split("/")[2], stream.BINANCE_REST.split("/")[2]}, {"data-stream.binance.vision", "data-api.binance.vision"})
        with self.assertRaises(ValueError):
            stream.connect("binance", "BTC/../X")


class FigureTests(unittest.TestCase):
    def test_second_and_cancel_estimate(self):
        data = Seconds(OrderBook(BOOK), T0, 10)
        data.depth(Depth(T0, ((BID, 99.99, 1.0), (ASK, 100.03, 7.0), (BID, 99.0, 1.0))))       # -4 bid, +2 ask; 99.0 is outside the band
        data.trade(Trade(T0 + 10, BID, 100.0, 1.0))
        self.assertEqual(data.series, [])
        self.assertTrue(data.advance(1.0))
        point, summary = data.series[0], data.summary()
        self.assertEqual((point["t"], point["updates"], point["updates_z"]), (1, 2, None))
        self.assertEqual((point["removed"]["bid"], point["added"]["ask"], point["traded"]["bid"]), (399.96, 200.06, 100.0))
        self.assertAlmostEqual(summary["cancelled_notional_estimate"], 299.96)
        self.assertEqual((summary["cancel_to_fill_estimate"], summary["cancel_share_estimate"]), (3.0, 0.75))
        self.assertEqual(point["quote_volatility_bps"], 0.0)

    def test_no_trades_gives_no_ratio_and_trades_never_give_negative_cancellations(self):
        data = Seconds(OrderBook(BOOK), T0, 10)
        data.advance(1.0)
        self.assertIsNone(data.summary()["cancel_to_fill_estimate"])
        self.assertIsNone(data.summary()["cancel_share_estimate"])
        data.trade(Trade(T0, ASK, 100.02, 1.0))
        data.advance(2.0)
        self.assertEqual(data.summary()["cancelled_notional_estimate"], 0.0)

    def test_quiet_seconds_are_filled_and_late_events_stay_in_the_open_second(self):
        data = Seconds(OrderBook(BOOK), T0, 10)
        data.advance(3.2)
        closed = [dict(p) for p in data.series]
        self.assertEqual([p["updates"] for p in closed], [0, 0, 0])
        data.depth(Depth(T0 + 100_000, ((BID, 99.99, 1.0),)))
        data.advance(4.0)
        self.assertEqual((data.series[:3], data.series[3]["updates"]), (closed, 1))

    def test_z_needs_fifteen_seconds_and_ignores_counting_noise(self):
        z = count_z([0] * 15 + [2])
        self.assertTrue(all(v != v for v in z[:15]))
        self.assertEqual(z[15], 2.0)                     # (2 - 0) / max(scale, 1), not an extreme value

    def test_baseline_across_captures(self):
        row = {"spread_bps_median": 1.0, "updates_per_second": 100.0, "cancel_share_estimate": 0.9}
        self.assertEqual(compare(row, [row] * 7), {"status": "collecting_baseline", "have": 7, "need": 8, "z": None})
        earlier = [{**row, "updates_per_second": float(v)} for v in (90, 95, 100, 100, 100, 105, 110, 100)]
        block = compare({**row, "updates_per_second": 200.0, "cancel_share_estimate": None}, earlier)
        self.assertEqual((block["status"], block["have"], block["z"]["spread_bps_median"], block["z"]["cancel_share_estimate"]), ("ok", 8, 0.0, None))
        self.assertGreater(block["z"]["updates_per_second"], 4)


    def test_first_sight_of_a_level_beyond_the_snapshot_is_not_an_addition(self):
        bids, asks = tuple((round(100 - i / 100, 2), 5.0) for i in range(6)), tuple((round(100.01 + i / 100, 2), 5.0) for i in range(12))
        session = Session("binance", simulation.SYMBOL, 10)
        session.load(Snapshot(bids, asks, 10, 6))                                   # the snapshot ends at 99.95
        for at, number, changes in ((0, 11, ()), (.1, 12, ((BID, 99.93, 150.0),)), (.5, 13, ((BID, 99.93, 0.0),)), (3, 14, ())):
            session.feed(Depth(T0 + int(at * 1e6), changes, number, number))         # 99.93 really held 200 before
        first = session.series[0]
        self.assertEqual((first["added"]["bid"], first["updates"]), (0.0, 2))
        self.assertEqual(first["removed"]["bid"], 14990)                            # 150 → 0 is known
        self.assertNotEqual(session.indicators()[0]["state"], "pattern_seen")

    def test_a_fill_just_before_the_first_update_is_kept(self):
        session = Session("binance", simulation.SYMBOL, 10)
        session.load(BOOK)
        session.feed(Trade(T0 - 500_000, BID, 100.0, 9.0))                           # long before: belongs to no update of the capture
        session.feed(Trade(T0 - 20_000, BID, 100.0, 5.0))
        session.feed(Depth(T0, ((BID, 100.0, 0.0),), 11, 11))
        session.feed(Depth(T0 + 2_000_000, (), 12, 12))
        self.assertEqual((session.summary()["traded_notional"], session.summary()["cancelled_notional_estimate"]), (500.0, 0.0))

    def test_fills_reported_after_a_large_move_still_count_as_traded(self):
        session = Session("binance", simulation.SYMBOL, 10)
        session.load(Snapshot(((100.0, 5.0), (99.7, 5.0)), ((100.01, 5.0), (100.05, 5.0)), 10, 1000))
        session.feed(Depth(T0, (), 11, 11))
        session.feed(Depth(T0 + 100_000, ((ASK, 100.01, 0.0), (ASK, 100.05, 0.0), (ASK, 100.4, 5.0), (BID, 100.3, 5.0)), 12, 12))
        for price in (100.01, 100.05):
            session.feed(Trade(T0 + 90_000, ASK, price, 5.0))
        session.feed(Depth(T0 + 2_000_000, (), 13, 13))
        self.assertEqual((session.summary()["traded_notional"], session.summary()["cancelled_notional_estimate"]), (1000, 0.0))

    def test_impossible_price_jump_is_a_bad_message(self):
        with self.assertRaises(BadMessage):
            stream.levels([["1e-320", "1"]])
        with self.assertRaises(BadMessage):
            OrderBook(BOOK).apply([(ASK, 100.02, 0.0), (ASK, 100.03, 0.0), (ASK, 101.0, 0.0), (ASK, 1e9, 1.0)])


class IndicatorTests(unittest.TestCase):
    def test_simulated_patterns_are_found_and_look_alikes_are_not(self):
        for pattern, expected in simulation.PATTERNS.items():
            with self.subTest(pattern=pattern):
                result = simulation.replay(simulation.simulate(pattern, seed=1))
                self.assertIs(result["simulation"], True)
                self.assertEqual({i["name"] for i in result["indicators"] if i["state"] == "pattern_seen"}, expected)
                for item in result["indicators"]:
                    self.assertLessEqual(len(item["examples"]), 5)
                    self.assertNotIn("manipulation", item["detail"])

    def layers(self, withdrawn, placed=None):
        watch = indicators.QuoteWatch()
        watch.withdrawn = [indicators.Quote(BID, 100 - i / 100, 5.0, 0.0, int(p * 1e6), 2.0, False, 0.0, int(t * 1e6))
                           for i, (t, p) in enumerate(zip(withdrawn, placed or [0] * len(withdrawn)))]
        return [len(group) for group in watch.layers()]

    def test_layers_are_found_wherever_the_second_starts(self):
        self.assertEqual(self.layers([2.0, 2.6, 3.1, 3.5]), [3])                    # 2.6 to 3.5
        self.assertEqual(self.layers([2.0, 2.1, 2.3, 2.4], [0, 0, 2.05, 0]), [3])   # the third was placed after the first had gone
        self.assertEqual(self.layers([2.0, 2.6, 3.2, 3.8]), [])
        self.assertEqual(self.layers([2.0, 2.1, 2.2, 5.0, 5.1, 5.2]), [3, 3])

    def test_too_few_levels_or_no_data_is_not_evaluated(self):
        session = Session("binance", simulation.SYMBOL, 10)
        session.load(Snapshot(((1.000e-5, 1e9), (0.999e-5, 1e9), (0.998e-5, 1e9)), ((1.001e-5, 1e9), (1.002e-5, 1e9)), 10, 1000))
        self.assertEqual({i["state"] for i in session.indicators()}, {"not_evaluated"})
        for number, size in enumerate((1e9, 1e12, 1e9, 1e9)):                       # a coarse tick leaves too few levels in the band
            session.feed(Depth(T0 + number * 1_100_000, ((BID, 0.999e-5, size),), 11 + number, 11 + number))
        self.assertEqual([i["state"] for i in session.indicators()], ["not_evaluated"] * 3)
        self.assertGreater(len(session.series), 1)

    def test_short_capture_does_not_judge_bursts(self):
        result = simulation.replay(simulation.simulate("calm", seed=1, seconds=12))
        self.assertEqual(result["indicators"][2]["state"], "not_evaluated")
        self.assertEqual(len(result["series"]), 12)


class CaptureTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.patches = [patch.object(config, "DB_PATH", Path(self.tmp.name) / "ob.sqlite3"),
                        patch.object(monitor_module, "clock", CLOCK, create=True), patch("socket.socket.connect", side_effect=AssertionError("network used in a test"))]
        for p in self.patches:
            p.start()
        migrate.upgrade()
        http.reset_state()
        self.monitor = Monitor()
        self.sim = simulation.simulate("calm", seed=3, seconds=10)
        book = self.sim["snapshot"]
        self.snapshot = Snapshot(stream.levels(book["bids"]), stream.levels(book["asks"]), book["lastUpdateId"], 1000)

    def tearDown(self):
        self.monitor.shutdown()
        self.assertFalse([t for t in threading.enumerate() if t.name.startswith("orderbook-")])
        for p in self.patches:
            p.stop()
        db.dispose_engines()
        self.tmp.cleanup()

    def run_capture(self, socket=None, seconds=10, target=None, **connect):
        connect = connect or {"return_value": socket}
        with patch.object(stream, "connect", **connect), patch.object(stream, "binance_snapshot", return_value=(self.snapshot, 100)):
            capture = self.monitor.start(target or instrument(), seconds)
            self.wait(capture)
        return capture.view()

    def wait(self, capture):
        end = time.monotonic() + 20
        while (capture.view()["status"] == "running" or self.monitor.active(capture.instrument_id)) and time.monotonic() < end:
            time.sleep(0.01)
        self.assertNotEqual(capture.view()["status"], "running")

    def test_complete_capture_is_stored_as_a_summary_only(self):
        socket = FakeSocket(self.sim["messages"])
        view = self.run_capture(socket)
        self.assertEqual((view["status"], view["reason"], view["gap_check"], view["mode"], view["simulation"]), ("done", None, "ok", "stream", False))
        self.assertEqual([p["t"] for p in view["series"]], list(range(1, 11)))
        self.assertEqual(view["summary"]["baseline"], {"status": "collecting_baseline", "have": 0, "need": 8, "z": None})
        self.assertTrue(socket.closed)
        json.dumps(view, allow_nan=False)
        with db.get_engine().connect() as conn:
            row = conn.execute(select(db.orderbook_captures)).mappings().one()
            calls = conn.execute(select(db.provider_calls.c.status)).scalars().all()
        self.assertEqual((row["capture_id"], row["status"], calls), (view["capture_id"], "done", ["ok"]))
        self.assertFalse({"series", "bids", "asks", "examples"} & set(row["summary"]))
        self.assertEqual(history.count("CRYPTO:SIM-USDT"), 1)

    def test_gap_ends_as_partial_and_is_not_used_as_baseline(self):
        messages = [m for m in self.sim["messages"]]
        depth = [i for i, m in enumerate(messages) if "depthUpdate" in m]
        del messages[depth[35]]
        view = self.run_capture(FakeSocket(messages))
        self.assertEqual((view["status"], view["gap_check"], len(view["series"])), ("partial", "gap", 3))
        self.assertIn("missing", view["reason"])
        self.assertIsNotNone(view["summary"])
        self.assertEqual(history.count("CRYPTO:SIM-USDT"), 0)

    def test_bad_message_and_lost_connection(self):
        cases = [(FakeSocket(self.sim["messages"][:40] + ["{broken"]), "could not be read"), (FakeSocket(self.sim["messages"][:40], then=stream.WebSocketException()), "lost")]
        for number, (socket, text) in enumerate(cases):
            view = self.run_capture(socket, target=instrument(f"CRYPTO:S{number}-USDT"))
            self.assertEqual(view["status"], "partial")
            self.assertIn(text, view["reason"])
            self.assertTrue(socket.closed)

    def test_nothing_usable_is_failed(self):
        view = self.run_capture(FakeSocket([], then=OSError("reset")))
        self.assertEqual((view["status"], view["summary"], view["series"], view["latest"]), ("failed", None, [], None))
        self.assertEqual({i["state"] for i in view["indicators"]}, {"not_evaluated"})
        self.assertTrue(view["reason"])

    def test_internal_error_ends_the_capture(self):
        with self.assertLogs("ml.orderbook.monitor", "ERROR"):
            view = self.run_capture(FakeSocket([], then=RuntimeError("bug")))
        self.assertEqual(view["status"], "failed")
        self.assertNotIn("bug", view["reason"])

    def test_message_and_byte_limits(self):
        for number, (name, value, most) in enumerate((("ORDERBOOK_MAX_MESSAGES", 60, 60), ("ORDERBOOK_MAX_BYTES", 20_000, len(self.sim["messages"]) - 20))):
            with patch.object(config, name, value):
                view = self.run_capture(FakeSocket(self.sim["messages"]), target=instrument(f"CRYPTO:L{number}-USDT"))
            self.assertEqual(view["status"], "partial")
            self.assertIn("limit", view["reason"])
            self.assertLessEqual(view["messages"], most)

    def test_silent_stream_is_not_reported_as_a_quiet_market(self):
        view = self.run_capture(FakeSocket(self.sim["messages"][:40], answers=False), seconds=30)
        self.assertEqual(view["status"], "partial")
        self.assertIn("silent", view["reason"])

    @staticmethod
    def steady(steps, arrival=lambda at: at):
        """Ten updates per second of one level near the best bid, each arriving at `arrival(its own second)`."""
        return [(arrival(i / 10), depth_message(i, 1001 + i, 1001 + i, [("1999.835", str(1 + i % 2))])) for i in range(steps)]

    def test_jump_in_exchange_time_never_invents_seconds(self):
        messages = [(0, depth_message(0, 1001, 1001)), (0.1, depth_message(110, 1002, 1002))]
        view = self.run_capture(FakeSocket(messages))
        self.assertEqual((view["status"], view["series"], history.count("CRYPTO:SIM-USDT")), ("failed", [], 0))
        messages = self.steady(26) + [(2.6, depth_message(26 + 40, 1027, 1027))]     # 4 s ahead: within the slack, still nothing invented
        view = self.run_capture(FakeSocket(messages, then=OSError("reset")), target=instrument("CRYPTO:J-USDT"))
        self.assertEqual((view["status"], len(view["series"])), ("partial", 2))

    def test_stalled_messages_count_in_their_own_second(self):
        view = self.run_capture(FakeSocket(self.steady(125, lambda at: 5.6 if 3 <= at < 5.6 else at)))
        self.assertEqual((view["status"], view["elapsed"]), ("done", 10.0))
        quotes = self.run_capture(FakeSocket(self.steady(125)), target=instrument("CRYPTO:Q-USDT"))
        self.assertEqual(view["series"], quotes["series"])
        self.assertEqual([p["updates"] for p in view["series"]], [9] + [10] * 9)          # second 1 starts 100 ms before the first update

    def test_quiet_market_is_closed_after_an_answered_ping(self):
        view = self.run_capture(FakeSocket(self.steady(20)))
        self.assertEqual((view["status"], len(view["series"])), ("done", 10))
        self.assertEqual([p["updates"] for p in view["series"]], [9, 10, 1] + [0] * 7)

    def test_unexpected_type_ends_as_partial_with_the_seconds_before(self):
        view = self.run_capture(FakeSocket(self.sim["messages"][:40] + ['{"data": {"e": []}}']))
        self.assertEqual(view["status"], "partial")
        self.assertGreaterEqual(len(view["series"]), 1)

    def test_blocked_thread_cannot_write_after_shutdown(self):
        release, entered = threading.Event(), threading.Event()

        def blocked(_):
            entered.set()
            release.wait(10)
            return self.snapshot, 1

        with patch.object(stream, "connect", return_value=FakeSocket(self.sim["messages"])), patch.object(stream, "binance_snapshot", side_effect=blocked), \
                patch.object(history, "save") as save, patch.object(monitor_module.store, "record_provider_call") as log:
            capture = self.monitor.start(instrument(), 10)
            self.assertTrue(entered.wait(5))
            self.monitor.shutdown(timeout=0.05)
            release.set()
            self.wait(capture)
        self.assertFalse(save.called or log.called)

    def test_rest_calls_write_no_log_rows_and_are_bounded(self):
        class Answer:
            status_code, chunks = 200, [b'{"lastUpdateId": 5, "bids": [["1", "2"]], "asks": [["2", "1"]]}']
            __enter__ = lambda self: self                       # noqa: E731
            __exit__ = lambda self, *_: None                    # noqa: E731
            iter_content = lambda self, size: iter(self.chunks)     # noqa: E731

        with patch.object(stream.requests, "get", return_value=Answer()) as get, patch("ml.data.store.record_provider_call") as log:
            self.assertEqual(stream.binance_snapshot("SIMUSDT")[0].last_id, 5)
            self.assertFalse(log.called)
            self.assertIs(get.call_args.kwargs["allow_redirects"], False)
            Answer.chunks = [b"x" * 1_500_000] * 2
            with self.assertRaises(ProviderError):
                stream.binance_snapshot("SIMUSDT")

    def test_join_busy_cooldown_and_shutdown(self):
        hold = threading.Event()
        with patch.object(stream, "connect", side_effect=lambda *a: FakeSocket(self.sim["messages"], hold=hold)), \
                patch.object(stream, "binance_snapshot", return_value=(self.snapshot, 100)):
            first = self.monitor.start(instrument(), 10)
            self.assertIs(self.monitor.start(instrument(), 60), first)
            second = self.monitor.start(instrument("CRYPTO:B-USDT"), 10)
            with self.assertRaises(CaptureRefused) as busy:
                self.monitor.start(instrument("CRYPTO:C-USDT"), 10)
            self.assertEqual(busy.exception.code, "CAPTURE_BUSY")
            self.assertGreaterEqual(busy.exception.retry_after, 1)
            hold.set()
            self.wait(first)
            self.wait(second)
            with self.assertRaises(CaptureRefused) as cooldown:
                self.monitor.start(instrument(), 10)
            self.assertEqual(cooldown.exception.code, "CAPTURE_COOLDOWN")
            self.assertTrue(1 <= cooldown.exception.retry_after <= 30)
            hold.clear()
            third = self.monitor.start(instrument("CRYPTO:C-USDT"), 60)
            self.monitor.shutdown()
            self.assertEqual(third.view()["status"], "failed")       # stopped before any data
            with self.assertRaises(CaptureRefused):
                self.monitor.start(instrument("CRYPTO:D-USDT"), 10)

    def test_blocked_stream_falls_back_to_sampled_snapshots(self):
        trades = [([{"id": 5, "price": 1.0, "size": 1.0}], 10), ([{"id": 6, "price": 2000.0, "size": 2.0}, {"id": 7, "price": 2100.0, "size": 2.0}], 10)]      # 2100 is outside the band
        with patch.object(config, "ORDERBOOK_SAMPLE_SECONDS", 0.05), patch.object(stream, "binance_trades", side_effect=trades) as read, \
                self.assertLogs("ml.orderbook.monitor", "WARNING"):
            view = self.run_capture(seconds=0.3, side_effect=OSError("blocked"))
        self.assertEqual(read.call_args.args, (simulation.SYMBOL, 6))
        self.assertEqual((view["status"], view["mode"], view["gap_check"]), ("done", "sampled_snapshots", "not_available"))
        self.assertGreaterEqual(len(view["series"]), 2)
        self.assertIsNone(view["series"][0]["updates"])
        self.assertEqual((view["summary"]["traded_notional"], view["summary"]["cancel_share_estimate"], view["summary"]["estimated"]), (4000, None, []))
        self.assertEqual({i["state"] for i in view["indicators"]}, {"not_evaluated"})

    def test_slow_first_snapshot_does_not_give_two_samples_of_one_second(self):
        waits = iter([0.7])

        def slow(_):
            time.sleep(next(waits, 0))
            return self.snapshot, 1

        with patch.object(stream, "ws_connect", None), patch.object(config, "ORDERBOOK_SAMPLE_SECONDS", 1.0), \
                patch.object(stream, "binance_trades", side_effect=ProviderUnavailable("down")), patch.object(stream, "binance_snapshot", side_effect=slow):
            capture = self.monitor.start(instrument(), 1.5)
            self.wait(capture)
        self.assertEqual([p["t"] for p in capture.view()["series"]], [1, 2])

    def test_missing_package_uses_snapshots_and_failure_is_reported(self):
        with patch.object(stream, "ws_connect", None):
            self.assertEqual(venue_for(instrument())["mode"], "sampled_snapshots")
            with patch.object(stream, "binance_trades", side_effect=ProviderUnavailable("down")), patch.object(config, "ORDERBOOK_SAMPLE_SECONDS", 0.01), \
                    patch.object(stream, "binance_snapshot", side_effect=ProviderUnavailable("down")):
                capture = self.monitor.start(instrument(), 10)
                self.wait(capture)
        self.assertEqual(capture.view()["status"], "failed")
        self.assertIn("could not be reached", capture.view()["reason"])

    def test_supported_venues(self):
        for item in (instrument(exchange="COINGECKO"), instrument(exchange="KRAKEN"), instrument(exchange="XNAS", asset_class="equity"), instrument(symbol="BAD/SYMBOL"),
                     instrument(exchange="COINBASE", symbol="ETH-USD")):
            with self.assertRaises(Unsupported):
                venue_for(item)
        with patch.dict("os.environ", {"AVENTRA_ORDERBOOK_COINBASE": "1"}):
            self.assertEqual(venue_for(instrument(exchange="COINBASE", symbol="ETH-USD"))["venue"], "coinbase")
        with patch.dict("os.environ", {"AVENTRA_ORDERBOOK": "0"}), self.assertRaises(Unsupported):
            venue_for(instrument())


class IsolationTests(unittest.TestCase):
    def test_product_code_never_imports_the_simulation(self):
        root = config.PROJECT_ROOT
        for path in [*(root / "backend").glob("*.py"), *(root / "backend" / "routes").glob("*.py"), *(root / "backend" / "services").glob("*.py"),
                     *(root / "ml" / "orderbook").glob("*.py")]:
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                names = [a.name for a in node.names] + [getattr(node, "module", None) or ""] if isinstance(node, (ast.Import, ast.ImportFrom)) else []
                self.assertFalse([n for n in names if "orderbook_simulation" in n], path)


class MigrationTests(unittest.TestCase):
    def test_0005_upgrades_and_downgrades(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(config, "DB_PATH", Path(folder) / "m.sqlite3"):
            alembic = migrate.alembic_config()
            command.upgrade(alembic, "0005")
            columns = {c["name"] for c in inspect(db.get_engine()).get_columns("orderbook_captures")}
            self.assertEqual(columns, {c.name for c in db.orderbook_captures.columns})
            command.downgrade(alembic, "0004")
            self.assertFalse(inspect(db.get_engine()).has_table("orderbook_captures"))
            db.dispose_engines()


if __name__ == "__main__":
    unittest.main()
