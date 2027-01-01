"""NSE through its MCP service: parsing, price correction and the limits its terms set. All prices are invented; nothing is requested from NSE."""
import json
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd
import requests
from sqlalchemy import func, select

from ml import config
from ml.data import cache, db, migrate, store, transient
from ml.data.corporate_actions import adjust_for_actions
from ml.instruments import master
from ml.news.finbert import FinBertUnavailable
from ml.providers import http, nse_mcp, registry
from ml.providers.base import InstrumentNotSupported, MalformedResponse, ProviderError

TODAY = pd.Timestamp(date.today())


def bars(closes, start="2026-01-05", opens=None, volume=1000.0):
    closes = np.asarray(closes, dtype=float)
    opens = closes if opens is None else np.asarray(opens, dtype=float)
    return pd.DataFrame({"date": pd.bdate_range(start, periods=len(closes)), "open": opens, "high": np.maximum(opens, closes), "low": np.minimum(opens, closes), "close": closes, "volume": volume})


class CorporateActionTests(unittest.TestCase):
    def test_bonus_is_removed_from_returns_and_volume(self):
        frame, items = adjust_for_actions(bars([200, 202, 101, 102]), [{"exDate": "2026-01-07", "actionType": "BONUS", "purpose": "Bonus 1:1", "adjustmentFactor": 0.5}])
        self.assertEqual(frame["close"].tolist(), [100, 101, 101, 102])
        self.assertEqual(frame["volume"].tolist(), [2000, 2000, 1000, 1000])
        self.assertEqual([(i["date"], i["treatment"], i["factor"]) for i in items], [("2026-01-07", "adjusted", 0.5)])

    def test_two_actions_multiply(self):
        frame, _ = adjust_for_actions(bars([400, 200, 200, 40]), [{"exDate": "2026-01-08", "purpose": "Split", "adjustmentFactor": 0.2}, {"exDate": "2026-01-06", "purpose": "Bonus", "adjustmentFactor": 0.5}])
        np.testing.assert_allclose(frame["close"], [40, 40, 40, 40])

    def test_factor_without_a_price_step_is_not_applied(self):
        frame, items = adjust_for_actions(bars([100, 101, 100]), [{"exDate": "2026-01-06", "purpose": "Bonus 1:1", "adjustmentFactor": 0.5}])
        self.assertEqual(frame["close"].tolist(), [100, 101, 100])
        self.assertEqual(items[0]["treatment"], "not_adjusted")

    def test_demerger_removes_only_the_overnight_gap(self):
        frame, items = adjust_for_actions(bars([100, 100, 88, 90], opens=[100, 100, 80, 88]), [{"exDate": "2026-01-07", "actionType": "OTHER", "purpose": "Demerger", "adjustmentFactor": 1.0}])
        self.assertEqual(items[0]["treatment"], "estimated")
        np.testing.assert_allclose(frame["close"], [80, 80, 88, 90])      # 100 → 80 overnight is gone, the move 80 → 88 on the day stays
        self.assertEqual(frame["volume"].tolist(), [1000] * 4)

    def test_dividend_is_context_and_actions_outside_the_window_are_dropped(self):
        frame, items = adjust_for_actions(bars([100, 99, 98]), [{"exDate": "2026-01-06", "actionType": "DIVIDEND", "purpose": "Dividend - Rs 1 Per Share", "adjustmentFactor": 1.0},
                                                               {"exDate": "2020-01-06", "purpose": "Bonus 1:1", "adjustmentFactor": 0.5}, {"exDate": None, "purpose": "broken"}])
        self.assertEqual(frame["close"].tolist(), [100, 99, 98])
        self.assertEqual([i["treatment"] for i in items], ["none"])

    def test_ex_date_without_a_session_moves_to_the_next_one(self):
        _, items = adjust_for_actions(bars([200, 200, 200, 200, 200, 100]), [{"exDate": "2026-01-10", "purpose": "Bonus 1:1", "adjustmentFactor": 0.5}])      # a Saturday
        self.assertEqual((items[0]["date"], items[0]["treatment"]), ("2026-01-12", "adjusted"))


class FakeNse:
    """Answers the three tools like the service does (event stream, text content), from an invented series."""

    def __init__(self, days=620, bonus_at=None, demerger_at=None, actions_error=False):
        rng = np.random.default_rng(7)
        self.days = pd.bdate_range(end=TODAY - pd.Timedelta(days=1), periods=days)
        self.close = 500 * np.exp(np.cumsum(rng.normal(0, 0.01, days)))
        self.open = np.r_[self.close[0], self.close[:-1]]
        self.volume = np.round(1e6 * np.exp(rng.normal(0, 0.2, days)))
        self.actions, self.actions_error, self.calls, self.hole = [], actions_error, [], None
        if bonus_at is not None:
            self.close[:bonus_at] *= 2
            self.open[:bonus_at] *= 2
            self.actions.append({"exDate": str(self.days[bonus_at].date()), "actionType": "BONUS", "purpose": "Bonus 1:1", "adjustmentFactor": 0.5})
        if demerger_at is not None:
            self.close[:demerger_at] *= 1.4
            self.open[:demerger_at] *= 1.4
            self.actions.append({"exDate": str(self.days[demerger_at].date()), "actionType": "OTHER", "purpose": "Demerger", "adjustmentFactor": 1.0})

    def __call__(self, method, url, json=None, headers=None, **_):
        assert url == nse_mcp.ENDPOINT
        if json["method"] == "initialize":
            return self._answer({"protocolVersion": nse_mcp.PROTOCOL_VERSION}, session="s1")
        if json["method"].startswith("notifications/"):
            return self._raw(b"", 202)
        name, args = json["params"]["name"], json["params"]["arguments"]
        self.calls.append((name, args))
        return self._answer({"content": [{"type": "text", "text": self._tool(name, args)}]})

    def _tool(self, name, args):
        if name == "get_corporate_actions":
            return json.dumps({"error": "lookup failed"} if self.actions_error else {"actions": self.actions})
        end = pd.Timestamp(args["endDate"])
        inside = np.flatnonzero((self.days > end - pd.DateOffset(months=args["months"])) & (self.days <= end))
        if not len(inside) or self.hole == args["endDate"]:
            return json.dumps({"error": "Symbol not found: X"})
        rows = [{"date": str(self.days[i].date()), "series": "EQ", "open": self.open[i], "high": max(self.open[i], self.close[i]) * 1.004, "low": min(self.open[i], self.close[i]) * 0.996,
                 "close": self.close[i], "volume": self.volume[i]} for i in inside]
        return json.dumps({"data": rows + [{**rows[-1], "series": "BL", "close": 1.0, "low": 1.0, "volume": 5}]})      # a small block-deal row on the last day

    def _answer(self, result, session=None):
        r = self._raw(b"event:message\ndata:" + json.dumps({"jsonrpc": "2.0", "id": 1, "result": result}).encode(), 200)
        r.headers.update({"Content-Type": "text/event-stream", **({"Mcp-Session-Id": session} if session else {})})
        return r

    @staticmethod
    def _raw(content, status):
        r = requests.Response()
        r.status_code, r._content = status, content
        return r


class NseTestCase(unittest.TestCase):
    environment = {"AVENTRA_NSE_MCP": "1", "AVENTRA_JOB_MODE": "sync", "UPSTOX_ACCESS_TOKEN": "", "ALPHAVANTAGE_API_KEY": "", "AVENTRA_MACRO": "0", "AVENTRA_GDELT": "off"}

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        tmp = Path(self.tmp.name)
        self.patches = [patch.dict(os.environ, self.environment), patch.object(config, "DB_PATH", tmp / "n.sqlite3"), patch.object(config, "ARTIFACT_DIR", tmp / "artifacts"), patch("time.sleep"),
                        patch("ml.news.ingest.get_news_analysis_service", side_effect=FinBertUnavailable("forced"))]
        for p in self.patches:
            p.start()
        self.clear()
        migrate.upgrade()
        row = master.instrument_row("XNSE:INVENTED", "INVENTED", "Invented Limited", "equity", "XNSE", country="IN", currency="INR", source="t", class_source="t", class_confidence=1)
        store.upsert_instruments([row], [], [])

    def clear(self):
        cache.invalidate()
        transient.clear()
        http.reset_state()
        nse_mcp.reset_state()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.clear()
        db.dispose_engines()
        self.tmp.cleanup()

    def history(self, fake, symbol="INVENTED"):
        with patch("requests.request", side_effect=fake):
            return nse_mcp.NseMcpProvider().history({"asset_class": "equity", "calendar_code": "XBOM", "timezone": "Asia/Kolkata"}, symbol)


class ProviderTests(NseTestCase):
    def test_two_years_in_eight_requests_without_gap_or_duplicate(self):
        fake = FakeNse()
        series = self.history(fake)
        self.assertEqual([name for name, _ in fake.calls].count("get_stock_history"), 8)
        expected = [d for d in fake.days if d > TODAY - pd.DateOffset(months=24)]
        self.assertEqual(len(series.frame), len(expected))
        self.assertTrue(series.frame["timestamp"].is_monotonic_increasing and series.frame["timestamp"].is_unique)
        self.assertEqual(str(series.frame["timestamp"].dt.tz), "UTC")
        self.assertAlmostEqual(series.frame["close"].iloc[-1], fake.close[-1])      # not the block-deal row

    def test_refresh_asks_only_for_the_newest_months(self):
        fake = FakeNse()
        first = self.history(fake)
        fake.calls.clear()
        second = self.history(fake)
        self.assertEqual([name for name, _ in fake.calls].count("get_stock_history"), 1)
        pd.testing.assert_frame_equal(first.frame, second.frame)

    def test_bonus_is_corrected(self):
        series = self.history(FakeNse(bonus_at=500))
        self.assertTrue(series.adjusted)
        self.assertLess(series.frame["close"].pct_change().abs().max(), 0.08)

    def test_failed_action_lookup_is_stated(self):
        series = self.history(FakeNse(actions_error=True))
        self.assertEqual(series.meta["corporate_actions"]["status"], "unavailable")
        self.assertIn("could not be checked", " ".join(series.meta["notes"]))

    def test_action_lookup_encodes_special_characters(self):
        fake = FakeNse()
        self.history(fake, "M&M")
        self.assertEqual({(name, args["symbol"]) for name, args in fake.calls}, {("get_stock_history", "M&M"), ("get_corporate_actions", "M%26M")})

    def test_unknown_symbol_and_hole_in_the_history(self):
        fake = FakeNse()
        fake.days = fake.days - pd.DateOffset(years=10)
        with self.assertRaises(InstrumentNotSupported):
            self.history(fake)
        nse_mcp.reset_state()
        fake = FakeNse()
        fake.hole = (TODAY - pd.DateOffset(months=6)).strftime("%Y-%m-%d")
        with self.assertRaises(MalformedResponse):
            self.history(fake)

    def test_only_read_tools_can_be_called(self):
        with patch("requests.request") as call, self.assertRaises(ValueError):
            nse_mcp.McpClient("nse_mcp", nse_mcp.ENDPOINT, 60).call("force_gc", {})
        call.assert_not_called()

    def test_expired_session_connects_again_and_service_errors_are_typed(self):
        fake, answers = FakeNse(), []

        def once_expired(method, url, json=None, **kwargs):
            if json["method"] == "tools/call" and not answers:
                answers.append(1)
                return fake._raw(b"session expired", 404)
            return fake(method, url, json=json, **kwargs)
        client = nse_mcp.McpClient("nse_mcp", nse_mcp.ENDPOINT, 600)
        with patch("requests.request", side_effect=once_expired):
            self.assertEqual(client.call("get_corporate_actions", {"symbol": "X"}), {"actions": []})
        broken = fake._raw(b'{"jsonrpc":"2.0","id":2,"error":{"code":-32000}}', 200)
        with patch("requests.request", return_value=broken), self.assertRaises(ProviderError):
            client.call("get_corporate_actions", {"symbol": "X"})

    def test_off_by_default_and_never_with_a_separate_worker(self):
        self.assertIn("nse_mcp", registry.providers())
        for env in ({"AVENTRA_NSE_MCP": ""}, {"AVENTRA_NSE_MCP": "0"}, {"AVENTRA_JOB_MODE": "external"}):
            with patch.dict(os.environ, env):
                self.assertNotIn("nse_mcp", registry.providers())


class PipelineTests(NseTestCase):
    def run_pipeline(self, fake, persist=True):
        from ml.pipelines.intelligence import run_intelligence
        with patch("requests.request", side_effect=fake):
            return run_intelligence("XNSE:INVENTED", persist=persist)

    def test_nothing_is_stored_and_no_model_is_fitted(self):
        with patch("ml.pipelines.intelligence.UnsupervisedDetector.fit", side_effect=AssertionError("model fitted")), patch("ml.adaptive.layer.fit_vae", side_effect=AssertionError("model fitted")), \
                patch("ml.adaptive.deviation.LedoitWolf", side_effect=AssertionError("model fitted")), patch("ml.adaptive.layer.TrajectoryMap.fit", side_effect=AssertionError("model fitted")):
            result = self.run_pipeline(FakeNse())
        self.assertEqual(result["data_source"]["market"]["provider"], "nse_mcp")
        self.assertEqual(result["models"]["isolation_forest"]["status"], "not_permitted")
        self.assertEqual(result["adaptive"]["status"], "ok")
        self.assertEqual({m["name"]: m["status"] for m in result["adaptive"]["deviations"]["metrics"]}, {"mahalanobis": "disabled", "cosine": "ok", "vae": "disabled"})
        self.assertEqual(result["adaptive"]["trajectory"]["status"], "not_available")
        self.assertIsNone(result["current_assessment"]["anomaly"]["scores"]["isolation_forest"])
        self.assertIsNotNone(result["current_assessment"]["anomaly"]["scores"]["fingerprint"])
        self.assertFalse((config.ARTIFACT_DIR / "models").exists())
        with db.get_engine().connect() as conn:
            for table in (db.prices, db.analysis_runs, db.fingerprints, db.anomalies, db.events, db.evidence, db.alerts):
                self.assertEqual(conn.execute(select(func.count()).select_from(table)).scalar(), 0, table.name)
        self.assertEqual(store.latest_run("XNSE:INVENTED")["run_id"], result["run_id"])      # still served, from memory

    def test_second_run_uses_memory(self):
        fake = FakeNse()
        self.run_pipeline(fake)
        fake.calls.clear()
        self.assertEqual(self.run_pipeline(fake)["data_source"]["market"]["cache"], "memory")
        self.assertEqual(fake.calls, [])

    def test_the_store_refuses_restricted_prices(self):
        with self.assertRaises(ValueError):
            store.upsert_prices(pd.DataFrame([{"instrument_id": "XNSE:INVENTED", "provider": "nse_mcp", "timestamp": TODAY, "close": 1.0}]))

    def test_bonus_day_is_normal_and_explained(self):
        fake = FakeNse(bonus_at=560)
        day = str(fake.days[560].date())
        result = self.run_pipeline(fake)
        self.assertNotIn(day, [e["trading_date"] for e in result["events"]])
        fake.actions = []      # the same prices without the correction: the false alarm this feature removes
        self.clear()
        raw = self.run_pipeline(fake)
        event = next(e for e in raw["events"] if e["trading_date"] == day)
        self.assertEqual(event["corporate_actions"], [])

    def test_demerger_day_is_not_scored(self):
        fake = FakeNse(demerger_at=619)      # the latest day
        current = self.run_pipeline(fake)["current_assessment"]
        self.assertEqual(current["anomaly"]["score_status"], "not_scored")
        item = next(i for i in current["evidence"] if i["type"] == "corporate_action")
        self.assertIn("Demerger", item["description"])
        self.assertNotIn("caused", item["description"])

    def test_dividend_on_the_latest_day_is_evidence(self):
        fake = FakeNse()
        fake.actions = [{"exDate": str(fake.days[-1].date()), "actionType": "DIVIDEND", "purpose": "Dividend - Rs 5 Per Share", "adjustmentFactor": 1.0}]
        current = self.run_pipeline(fake)["current_assessment"]
        self.assertEqual(current["anomaly"]["score_status"], "scored")
        self.assertIn("corporate_action", {i["type"] for i in current["evidence"]})


if __name__ == "__main__":
    unittest.main()
