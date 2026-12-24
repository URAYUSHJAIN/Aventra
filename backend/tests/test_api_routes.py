"""API tests: instrument search/resolve, snapshots, providers, intelligence and typed data-availability states.
External providers are mocked or replaced by the synthetic TEST:DEMO fixture, so these tests run offline."""
import json
import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import requests

from backend.app import create_app
from backend.services import intelligence_service
from ml import config
from ml.data import cache, db, store
from ml.instruments import master
from ml.news.finbert import FinBertUnavailable
from ml.providers import http


def fake_response(status=200, body=None, text=None):
    r = requests.Response()
    r.status_code = status
    r._content = text.encode() if text is not None else json.dumps(body).encode()
    return r


class ApiTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        cache.invalidate()
        http.reset_state()
        intelligence_service._cache.clear()
        self.patches = [patch.dict(os.environ, {"AVENTRA_ENABLE_SYNTHETIC_TEST_DATA": "1", "ALPHAVANTAGE_API_KEY": "", "UPSTOX_ACCESS_TOKEN": "",
                                                "AVENTRA_DEFAULT_WATCHLIST": "FX:USDINR,XNAS:AAPL", "AVENTRA_JOB_MODE": "sync"}),
                        patch.object(config, "DB_PATH", Path(self.tmp.name) / "api.sqlite3"), patch.object(config, "ARTIFACT_DIR", Path(self.tmp.name) / "artifacts"),
                        patch("time.sleep")]
        for p in self.patches:
            p.start()
        self.client = create_app({"TESTING": True}).test_client()
        from ml.providers.synthetic_test import SyntheticTestProvider
        store.upsert_instruments(*SyntheticTestProvider().list_instruments())
        rows = [master.instrument_row("XNAS:AAPL", "AAPL", "Apple Inc.", "equity", "XNAS", country="US", currency="USD", source="t", class_source="t", class_confidence=1),
                master.instrument_row("FX:USDINR", "USDINR", "US Dollar / Indian Rupee (USD/INR)", "forex", "FX", currency="INR", source="t", class_source="t", class_confidence=1),
                master.instrument_row("XLON:VOD", "VOD", "Vodafone Group", "equity", "XLON", country="GB", currency="GBP", source="t", class_source="t", class_confidence=1)]
        maps = [{"instrument_id": "FX:USDINR", "provider": "frankfurter", "provider_symbol": "USDINR", "priority": 10}]
        store.upsert_instruments(rows, master.alias_rows("XNAS:AAPL", strong=["Apple"], tickers=["AAPL"]), maps)

    def tearDown(self):
        for p in self.patches:
            p.stop()
        cache.invalidate()
        intelligence_service._cache.clear()
        db.dispose_engines()
        self.tmp.cleanup()


class DiscoveryTests(ApiTestCase):
    def test_health_reports_database_and_master(self):
        data = self.client.get("/api/health").get_json()["data"]
        self.assertEqual(data["database"], "ok")
        self.assertEqual(data["instrument_master_size"], 4)

    def test_search_is_ranked_paginated_and_filtered(self):
        data = self.client.get("/api/instruments/search?q=apple").get_json()["data"]
        self.assertEqual(data["items"][0]["instrument_id"], "XNAS:AAPL")
        self.assertEqual(data["items"][0]["asset_class"], "equity")
        page = self.client.get("/api/instruments/search?q=a&limit=1").get_json()["data"]
        self.assertIsNotNone(page["next_cursor"])
        self.assertEqual(self.client.get("/api/instruments/search?q=apple&asset_class=forex").get_json()["data"]["items"], [])
        self.assertEqual(self.client.get("/api/instruments/search?q=a&asset_class=nonsense").status_code, 400)
        self.assertEqual(self.client.get("/api/instruments/search?q=").status_code, 400)

    def _bitcoin_listings(self):
        def row(iid, symbol, name, exchange, popularity, **kwargs):
            return {**master.instrument_row(iid, symbol, name, "crypto", exchange, currency="USD", source="t", class_source="t", class_confidence=1, **kwargs),
                    "popularity": popularity}
        rows = [row("CRYPTO:CG-bitcoin", "BTC", "Bitcoin", "COINGECKO", 1.0, capabilities={"has_ohlc": False}),
                row("CRYPTO:BTC-USDT", "BTCUSDT", "BTC / USDT", "BINANCE", 1.1), row("CRYPTO:CB-BTC-USD", "BTC-USD", "BTC / USD", "COINBASE", 1.2)]
        aliases = [a for r in rows for a in master.alias_rows(r["instrument_id"], strong=["Bitcoin"])]
        maps = [{"instrument_id": r["instrument_id"], "provider": p, "provider_symbol": r["symbol"], "priority": 10}
                for r, p in zip(rows, ("coingecko", "binance", "coinbase"))]
        store.upsert_instruments(rows, aliases, maps)

    def _search(self, query):
        with patch("requests.request", side_effect=AssertionError("search must not call a provider")):
            return self.client.get(f"/api/instruments/search?{query}").get_json()["data"]

    def test_search_recommends_one_ready_ohlc_listing(self):
        self._bitcoin_listings()
        items = self._search("q=bitcoin")["items"]
        self.assertEqual(items[0]["instrument_id"], "CRYPTO:CG-bitcoin")     # ranking is unchanged
        self.assertEqual({i["availability"] for i in items}, {"ready"})
        self.assertEqual([i["instrument_id"] for i in items if i["recommended"]], ["CRYPTO:BTC-USDT"])
        self._store_run("CRYPTO:CB-BTC-USD")
        items = self._search("q=bitcoin")["items"]
        self.assertEqual([i["instrument_id"] for i in items if i["recommended"]], ["CRYPTO:CB-BTC-USD"])
        first = self._search("q=bitcoin&limit=1")
        second = self._search(f"q=bitcoin&limit=1&cursor={first['next_cursor']}")
        self.assertFalse(second["items"][0]["recommended"])

    def _store_run(self, instrument_id):
        with store.begin() as conn:
            conn.execute(db.analysis_runs.insert().values(run_id=f"run-{instrument_id}", instrument_id=instrument_id, created_at=store.now_utc(),
                                                          pipeline_version="t", result={}))

    def test_search_availability_and_tie_break(self):
        def listing(iid, exchange):
            return master.instrument_row(iid, iid.split(":")[1], "Twin Industries", "equity", exchange, country="IN", currency="INR",
                                         source="t", class_source="t", class_confidence=1)
        store.upsert_instruments([listing("XBOM:500001", "XBOM"), listing("XNSE:TWINLONG", "XNSE")], [],
                                 [{"instrument_id": "XNSE:TWINLONG", "provider": "upstox", "provider_symbol": "k", "priority": 10}])
        items = self._search("q=twin industries")["items"]
        self.assertEqual([(i["instrument_id"], i["availability"], i["recommended"]) for i in items],
                         [("XBOM:500001", "needs_key", False), ("XNSE:TWINLONG", "needs_key", False)])
        with patch.dict(os.environ, {"UPSTOX_ACCESS_TOKEN": "test-token"}):
            items = self._search("q=twin industries")["items"]
        self.assertEqual([(i["instrument_id"], i["availability"], i["recommended"]) for i in items],
                         [("XNSE:TWINLONG", "ready", True), ("XBOM:500001", "needs_key", False)])
        self.assertEqual(self._search("q=vodafone")["items"][0]["availability"], "unknown")

    def test_instrument_detail_lists_provider_configuration(self):
        data = self.client.get("/api/instruments/XNAS:AAPL").get_json()["data"]
        self.assertEqual(data["data_providers"][0]["provider"], "alpha_vantage")
        self.assertFalse(data["data_providers"][0]["configured"])
        self.assertEqual(self.client.get("/api/instruments/XNAS:NOPE").status_code, 404)
        self.assertEqual(self.client.get("/api/instruments/BAD:ID").get_json()["code"], "INVALID_INSTRUMENT_ID")

    def test_resolve_reports_unconfigured_fred(self):
        with patch.dict(os.environ, {"FRED_API_KEY": ""}):
            data = self.client.post("/api/instruments/resolve", json={"query": "treasury"}).get_json()["data"]
        self.assertEqual(data["providers"][0]["status"], "PROVIDER_UNAVAILABLE")
        self.assertEqual(self.client.post("/api/instruments/resolve", json={}).status_code, 400)

    def test_provider_matrix(self):
        providers = {p["provider"]: p for p in self.client.get("/api/providers").get_json()["data"]["providers"]}
        self.assertNotIn("yahoo_finance_chart", providers)
        self.assertFalse(providers["alpha_vantage"]["configured"])
        self.assertEqual(providers["alpha_vantage"]["unavailable_reason"], "missing_credentials")

    def test_default_watchlist_comes_from_configuration(self):
        data = self.client.get("/api/watchlists/default").get_json()["data"]
        self.assertEqual([i["instrument_id"] for i in data["items"]], ["FX:USDINR", "XNAS:AAPL"])


class DataStateTests(ApiTestCase):
    def test_missing_credentials_is_explicit_provider_unavailable(self):
        response = self.client.get("/api/market/XNAS:AAPL")
        self.assertEqual(response.status_code, 503)
        body = response.get_json()
        self.assertEqual(body["code"], "PROVIDER_UNAVAILABLE")
        self.assertIn("Data unavailable / insufficient source data", body["error"])
        self.assertIn("ALPHAVANTAGE_API_KEY", body["attempts"][0]["detail"])

    def test_unsupported_exchange_and_unknown_instrument(self):
        self.assertEqual(self.client.get("/api/market/XLON:VOD").get_json()["code"], "NO_PROVIDER_FOR_ASSET")
        self.assertEqual(self.client.get("/api/intelligence/XNSE:NOTREAL").status_code, 404)
        self.assertEqual(self.client.get("/api/market/bad!id").status_code, 400)

    def test_snapshot_uses_real_provider_series_and_never_invents_volume(self):
        body = {"rates": {f"2026-0{m}-{d:02d}": {"INR": 83 + m / 10 + d / 1000} for m in (6, 7, 8) for d in range(1, 29)}}
        with patch("requests.request", return_value=fake_response(body=body)):
            data = self.client.get("/api/market/FX:USDINR").get_json()["data"]
        self.assertEqual(data["value_kind"], "reference_rate")
        self.assertEqual(data["data_source"]["provider"], "frankfurter")
        self.assertIsNone(data["volume"])
        self.assertEqual(data["instrument"]["currency"], "INR")

    def test_batch_snapshots_carry_per_item_state(self):
        items = self.client.get("/api/market/snapshots?ids=XNAS:AAPL,XLON:VOD,BAD:X").get_json()["data"]["items"]
        self.assertEqual([i["status"] for i in items], ["PROVIDER_UNAVAILABLE", "NO_PROVIDER_FOR_ASSET", "INVALID_INSTRUMENT_ID"])
        self.assertTrue(all(i["snapshot"] is None for i in items))


    def test_batch_survives_an_instrument_without_a_completed_bar(self):
        today = datetime.now(timezone.utc).date()
        rows = [[int(datetime(today.year, today.month, today.day, tzinfo=timezone.utc).timestamp() * 1000), "1", "2", "0.5", "1.5", "10"]]
        store.upsert_instruments([master.instrument_row("CRYPTO:NEW-USDT", "NEWUSDT", "NEW / USDT", "crypto", "BINANCE", currency="USDT", source="t",
                                                        class_source="t", class_confidence=1)], [],
                                 [{"instrument_id": "CRYPTO:NEW-USDT", "provider": "binance", "provider_symbol": "NEWUSDT", "priority": 10}])
        with patch("requests.request", return_value=fake_response(body=rows)):
            response = self.client.get("/api/market/snapshots?ids=CRYPTO:NEW-USDT,XLON:VOD")
            single = self.client.get("/api/market/CRYPTO:NEW-USDT")
        self.assertEqual(response.status_code, 200)
        items = response.get_json()["data"]["items"]
        self.assertEqual([i["status"] for i in items], ["INSUFFICIENT_SOURCE_DATA", "NO_PROVIDER_FOR_ASSET"])
        self.assertIn("No completed observation", items[0]["error"])
        self.assertEqual(single.status_code, 422)


@patch("ml.correlation.correlate.semantic.similarities", return_value=None)
@patch("ml.news.ingest.get_news_analysis_service", side_effect=FinBertUnavailable("forced"))
class IntelligenceTests(ApiTestCase):
    def test_summary_view_only_drops_the_large_parts(self, _finbert, _sim):
        full = self.client.get("/api/intelligence/TEST:DEMO").get_json()["data"]
        short = self.client.get("/api/intelligence/TEST:DEMO?view=summary").get_json()["data"]
        again = self.client.get("/api/intelligence/TEST:DEMO").get_json()["data"]
        self.assertEqual(again, full)                                    # the cached result was not changed
        self.assertNotIn("view", full)
        self.assertTrue(full["events"] and full["events"][0]["evidence"] and full["fingerprint"]["series"] and full["adaptive"]["series"])
        expected = {**full, "view": "summary", "events": [{k: v for k, v in e.items() if k != "evidence"} for e in full["events"]],
                    "fingerprint": {k: v for k, v in full["fingerprint"].items() if k != "series"},
                    "adaptive": {k: v for k, v in full["adaptive"].items() if k != "series"}}
        self.assertEqual(short, expected)

    def test_unknown_view_is_rejected_and_pending_result_is_shortened(self, _finbert, _sim):
        self.assertEqual(self.client.get("/api/intelligence/TEST:DEMO?view=full").status_code, 400)
        previous = {"events": [{"event_id": "e", "evidence": [1]}], "fingerprint": {"score": 1, "series": {}}}
        pending = intelligence_service.AnalysisPending({"status": "queued", "id": 1}, previous)
        with patch.object(intelligence_service, "get_intelligence", side_effect=pending):
            response = self.client.get("/api/intelligence/TEST:DEMO?view=summary")
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.get_json()["data"]["previous_result"], {"view": "summary", "events": [{"event_id": "e"}], "fingerprint": {"score": 1}})

    def test_intelligence_round_trip_on_test_fixture(self, _finbert, _sim):
        data = self.client.get("/api/intelligence/TEST:DEMO").get_json()["data"]
        self.assertEqual(data["instrument_id"], "TEST:DEMO")
        self.assertIn("versions", data)
        event_id, anomaly_id = data["events"][0]["event_id"], data["events"][0]["anomaly"]["anomaly_id"]
        self.assertEqual(self.client.get("/api/fingerprint/TEST:DEMO").get_json()["data"]["instrument_id"], "TEST:DEMO")
        anomaly = self.client.get("/api/anomaly/TEST:DEMO").get_json()["data"]
        self.assertIn("isolation_forest", anomaly["models"])
        self.assertEqual(anomaly["escalation"], data["escalation"])
        self.assertEqual(anomaly["escalation"]["status"], "ok")
        self.assertIn("state", data["events"][0]["correlation"]["agreement"])
        self.assertEqual(self.client.get(f"/api/anomalies/{anomaly_id}").get_json()["data"]["anomaly_id"], anomaly_id)
        self.assertEqual(self.client.get(f"/api/events/{event_id}").get_json()["data"]["event_id"], event_id)
        self.assertEqual(self.client.get("/api/events/TEST:DEMO").get_json()["data"]["events"][0]["event_id"], event_id)
        self.assertIn(self.client.get("/api/risk/TEST:DEMO").get_json()["data"]["current"]["level"], {"LOW", "MODERATE", "ELEVATED", "HIGH"})
        evidence = self.client.get(f"/api/evidence/{anomaly_id}").get_json()["data"]["evidence"]
        self.assertTrue(evidence and all("provenance" in item for item in evidence))
        self.assertIn("cross_source_agreement", {item["signal"] for item in evidence})     # the stored chain keeps the direction check
        self.assertEqual(self.client.post("/api/anomaly/detect", json={"instrument_id": "TEST:DEMO"}).status_code, 200)
        self.assertEqual(self.client.get("/api/evidence/AN-MISSING").status_code, 404)

    def test_news_endpoint_for_instrument(self, _finbert, _sim):
        data = self.client.get("/api/news?instrument=TEST:DEMO&limit=3").get_json()["data"]
        self.assertEqual(len(data["items"]), 3)
        self.assertEqual(data["data_source"]["sentiment_status"], "cached_demo_outputs")


class AnalyzeContractTests(ApiTestCase):
    @patch("backend.routes.news_routes.get_news_analysis_service")
    def test_analyze_keeps_original_fields_and_adds_new_ones(self, get_service):
        get_service.return_value.analyze.return_value = {"label": "negative", "positive_probability": 0.05, "neutral_probability": 0.15, "negative_probability": 0.8, "sentiment_score": -0.75}
        data = self.client.post("/api/news/analyze", json={"text": " Profit fell. "}).get_json()["data"]
        for key in ("label", "positive_probability", "neutral_probability", "negative_probability", "sentiment_score"):
            self.assertIn(key, data)
        self.assertEqual((data["sentiment"], data["confidence"], data["source"], data["text"]), ("negative", 0.8, "user_input", "Profit fell."))

    def test_text_too_long_is_413(self):
        self.assertEqual(self.client.post("/api/news/analyze", json={"text": "x" * 12001}).status_code, 413)


if __name__ == "__main__":
    unittest.main()
