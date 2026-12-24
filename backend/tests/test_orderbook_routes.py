"""Order-book endpoints against the contract. The exchange connection is faked, so these tests run offline."""
import json
import threading
import time
from unittest.mock import patch

from backend.services import orderbook_service
from backend.tests.test_api_routes import ApiTestCase
from ml.data import store
from ml.evaluation import orderbook_simulation as simulation
from ml.instruments import master
from ml.orderbook import monitor as monitor_module, stream
from ml.orderbook.book import Snapshot
from ml.orderbook.monitor import Monitor
from ml.tests.test_orderbook import CLOCK, FakeSocket

IID = "CRYPTO:SIM-USDT"
CAPTURE_KEYS = {"capture_id", "instrument_id", "venue", "symbol", "status", "reason", "mode", "simulation", "started_at", "seconds", "elapsed", "messages",
                "gap_check", "band_bps", "latest", "series", "summary", "indicators", "caption", "attribution"}
POINT_KEYS = {"t", "mid", "spread_bps", "imbalance", "updates", "quote_volatility_bps", "added", "removed", "traded", "updates_z"}
SUMMARY_KEYS = {"spread_bps_median", "imbalance_mean", "quote_volatility_bps", "updates_per_second", "traded_notional", "removed_notional",
                "cancelled_notional_estimate", "cancel_to_fill_estimate", "cancel_share_estimate", "measured", "estimated", "baseline"}


class OrderbookRouteTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        rows = [master.instrument_row(iid, simulation.SYMBOL, "Simulated / Tether", "crypto", exchange, currency="USDT", source="t", class_source="t", class_confidence=1)
                for iid, exchange in ((IID, "BINANCE"), ("CRYPTO:SIMB-USDT", "BINANCE"), ("CRYPTO:SIMC-USDT", "BINANCE"), ("CRYPTO:CB-ETH-USD", "COINBASE"))]
        store.upsert_instruments(rows)
        self.monitor, self.hold = Monitor(), threading.Event()
        sim = simulation.simulate("calm", seed=3, seconds=10)
        book = sim["snapshot"]
        snapshot = Snapshot(stream.levels(book["bids"]), stream.levels(book["asks"]), book["lastUpdateId"], 1000)
        self.fakes = [patch.object(orderbook_service, "monitor", self.monitor), patch.object(monitor_module, "clock", CLOCK), patch.object(stream, "binance_snapshot", return_value=(snapshot, 1)),
                      patch.object(stream, "connect", side_effect=lambda *a: FakeSocket(sim["messages"], hold=self.hold))]
        for p in self.fakes:
            p.start()

    def tearDown(self):
        self.monitor.shutdown()
        for p in self.fakes:
            p.stop()
        super().tearDown()

    def post(self, iid=IID, body=None, **kwargs):
        return self.client.post(f"/api/orderbook/{iid}/captures", json=body if body is not None else {"seconds": 10}, **kwargs)

    def test_overview(self):
        data = self.client.get(f"/api/orderbook/{IID}").get_json()["data"]
        self.assertEqual(data, {"supported": True, "reason": None, "venue": "binance", "symbol": simulation.SYMBOL, "mode": "stream", "default_seconds": 30,
                                "max_seconds": 60, "active_capture_id": None, "baseline": {"status": "collecting_baseline", "have": 0, "need": 8}, "last_capture": None})
        for iid in ("XNAS:AAPL", "TEST:DEMO", "CRYPTO:CB-ETH-USD"):
            response = self.client.get(f"/api/orderbook/{iid}")
            data = response.get_json()["data"]
            self.assertEqual((response.status_code, data["supported"], data["venue"], data["symbol"], data["mode"]), (200, False, None, None, None))
            self.assertTrue(data["reason"].endswith("."))
        self.assertEqual(self.client.get("/api/orderbook/XNAS:NOPE").status_code, 404)
        self.assertEqual(self.client.get("/api/orderbook/BAD:ID").status_code, 400)

    def test_capture_lifecycle(self):
        response = self.post()
        first = response.get_json()["data"]
        self.assertEqual((response.status_code, first["status"], set(first)), (202, "running", CAPTURE_KEYS))
        self.assertEqual(self.post().get_json()["data"]["capture_id"], first["capture_id"])                     # joins the running one
        self.assertEqual(self.client.get(f"/api/orderbook/{IID}").get_json()["data"]["active_capture_id"], first["capture_id"])
        self.assertEqual(self.post("CRYPTO:SIMB-USDT").status_code, 202)
        busy = self.post("CRYPTO:SIMC-USDT")
        self.assertEqual((busy.status_code, busy.get_json()["code"]), (429, "CAPTURE_BUSY"))
        self.assertIsInstance(busy.get_json()["retry_after"], int)
        self.hold.set()
        end = time.monotonic() + 20
        while time.monotonic() < end:
            data = self.client.get(f"/api/orderbook/captures/{first['capture_id']}").get_json()["data"]
            if data["status"] != "running":
                break
            threading.Event().wait(0.01)
        self.assertEqual((data["status"], set(data), set(data["series"][0]), set(data["summary"])), ("done", CAPTURE_KEYS, POINT_KEYS, SUMMARY_KEYS))
        self.assertIs(data["simulation"], False)
        self.assertEqual([i["name"] for i in data["indicators"]], ["spoofing_like", "layering_like", "quote_stuffing_like"])
        self.assertIn("not evidence of manipulation", data["caption"])
        overview = self.client.get(f"/api/orderbook/{IID}").get_json()["data"]
        self.assertEqual((overview["active_capture_id"], overview["baseline"]["have"], overview["last_capture"]), (None, 1, data))
        self.assertNotIn('"simulation": true', json.dumps(overview))
        cooldown = self.post().get_json()
        self.assertEqual((cooldown["success"], cooldown["code"]), (False, "CAPTURE_COOLDOWN"))
        self.assertTrue(1 <= cooldown["retry_after"] <= 30)

    def test_invalid_requests(self):
        for body in ({"seconds": 9}, {"seconds": 61}, {"seconds": "30"}, {"seconds": True}, {"seconds": 30.5}, {"seconds": None}, [30]):
            self.assertEqual(self.post(body=body).status_code, 400, body)
        self.assertEqual(self.client.post(f"/api/orderbook/{IID}/captures", data="{", content_type="application/json").status_code, 400)
        refused = self.post("XNAS:AAPL")
        self.assertEqual((refused.status_code, refused.get_json()["code"]), (422, "ORDERBOOK_UNSUPPORTED"))
        self.assertEqual(self.post("XNAS:NOPE").status_code, 404)
        self.assertEqual(self.client.get("/api/orderbook/captures/OB-unknown").get_json()["code"], "NOT_FOUND")

    def test_empty_body_uses_the_default(self):
        self.assertEqual(self.client.post(f"/api/orderbook/{IID}/captures").get_json()["data"]["seconds"], 30)
