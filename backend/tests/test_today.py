"""/api/today and the peer comparison on stored runs (offline; no analysis may start)."""
import json
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from sqlalchemy import insert

from backend.services import today_service as svc
from backend.tests import test_api_routes as api
from ml import config
from ml.data import db, store
from ml.data.calendars import missed_sessions
from ml.instruments import master
from ml.news.finbert import FinBertUnavailable

NOW = datetime(2026, 12, 24, 13, 0, tzinfo=timezone.utc)      # a Thursday
CALENDAR = {"crypto": "24/7", "forex": "24/5", "mutual_fund": "XBOM", "equity": "XNYS"}


def save(iid, name, cls="crypto", date="2026-12-23", score=0.3, limit=0.6, triggers=None, days=None, adaptive=None, at=NOW, run="1", attribution=None, isin=None, symbol=None):
    """One stored run with only the parts /api/today reads. days: {date: triggers} of the series."""
    symbol = symbol or iid.split(":")[1].replace("CB-", "").replace("-", "")
    asset = {"instrument_id": iid, "symbol": symbol, "name": name, "asset_class": cls, "exchange": "X", "calendar": CALENDAR[cls]}
    triggers = triggers if triggers is not None else (["adaptive_limit"] if score is not None and score >= limit else [])
    block = adaptive or {"status": "ok", "reason": None, "verdict": {"state": "calm_unusual" if triggers else "calm_usual"},
                         "current": {"date": date, "in_progress": False, "score": score, "fixed_limit": 0.65, "limit": limit, "triggers": triggers},
                         "series": [{"date": d, "score": 0.5, "limit": 0.6, "triggers": t} for d, t in (days or {date: triggers}).items()]}
    result = {"asset": asset, "market": {"latest": {"trading_date": date}, "series": [{"date": date, "close": 1.0}] * 250},
              "current_assessment": {"anomaly": {"anomaly_score": score or 0.0, "score_status": "scored" if score is not None else "not_scored", "is_anomaly": False,
                                                 "contributing_features": [{"label": "Trading volume"}]}, "attribution": attribution}}
    if adaptive != "none":
        result["adaptive"] = block
    with store.begin() as conn:
        conn.execute(insert(db.analysis_runs).values(run_id=f"RUN-{iid}-{run}", instrument_id=iid, created_at=at, pipeline_version="t", result=result))
    store.upsert_instruments([master.instrument_row(iid, symbol, name, cls, "BINANCE" if cls == "crypto" else "FX", isin=isin, source="t", class_source="t", class_confidence=1)])


class TodayTestCase(api.ApiTestCase):
    def setUp(self):
        super().setUp()
        svc._runs.clear()
        clock = patch.object(store, "now_utc", return_value=NOW)
        clock.start()
        self.addCleanup(clock.stop)
        started = patch("backend.services.intelligence_service.run_intelligence", side_effect=AssertionError("an analysis was started"))
        started.start()
        self.addCleanup(started.stop)

    def today(self):
        response = self.client.get("/api/today")
        self.assertEqual(response.status_code, 200)
        return response.get_json()["data"]

    def peers(self, iid, day="2026-12-23"):
        return self.client.get(f"/api/today/peers/{iid}?day={day}").get_json()["data"]


class TodayTests(TodayTestCase):
    def test_empty(self):
        data = self.today()
        self.assertEqual((data["analysed"], data["ranked"], data["without_limit"]), (0, [], []))

    def test_ranked_by_score_over_own_limit_with_the_newest_run(self):
        save("CRYPTO:AAA-USDT", "Aaa / USDT", score=0.60, limit=0.80)      # 0.75: higher score, but less unusual for itself
        save("CRYPTO:BBB-USDT", "Bbb / USDT", score=0.45, limit=0.30, attribution={"status": "ok", "contributions": [
            {"label": "Trend and momentum", "percent": 50.0, "effect": "lowers"}, {"label": "Price return", "percent": 40.0, "effect": "raises"}]})      # 1.5
        save("CRYPTO:AAA-USDT", "Aaa / USDT", score=0.90, limit=0.30, at=NOW - timedelta(days=1), run="0")      # an older run is ignored
        data = self.today()
        self.assertEqual([(r["short_name"], r["ratio"], r["unusual"]) for r in data["ranked"]], [("Bbb", 1.5, True), ("Aaa", 0.75, False)])
        first, second = data["ranked"]
        self.assertEqual(first["driver"], {"label": "Price return", "percent": 40.0, "source": "attribution"})
        self.assertEqual(second["driver"], {"label": "Trading volume", "percent": None, "source": "deviation"})
        self.assertEqual((first["score"], first["adaptive_limit"], first["fixed_limit"], first["triggers"], first["date"]), (0.45, 0.30, 0.65, ["adaptive_limit"], "2026-12-23"))
        self.assertFalse(data["method"]["validated"])

    def test_older_rows_are_marked_and_never_above_current_ones(self):
        save("CRYPTO:OLD-USDT", "Old / USDT", date="2026-12-18", score=0.9, limit=0.3)
        save("CRYPTO:NEW-USDT", "New / USDT", score=0.1, limit=0.6)
        rows = self.today()["ranked"]
        self.assertEqual([r["short_name"] for r in rows], ["New", "Old"])
        self.assertEqual(rows[0]["freshness"], {"status": "current", "missed_sessions": 0, "expected_date": None})
        self.assertEqual(rows[1]["freshness"], {"status": "older", "missed_sessions": 5, "expected_date": "2026-12-23"})

    def test_without_an_adaptive_limit_listed_separately_with_the_reason(self):
        save("CRYPTO:YNG-USDT", "Young / USDT", adaptive={"status": "insufficient_history", "reason": "The adaptive limit needs at least 120 earlier scores; 60 are available."})
        save("CRYPTO:ERR-USDT", "Err / USDT", adaptive={"status": "failed", "reason": "internal_error"})
        save("CRYPTO:PRE-USDT", "Pre / USDT", adaptive="none")
        save("CRYPTO:GAP-USDT", "Gap / USDT", score=None)
        data = self.today()
        self.assertEqual(data["ranked"], [])
        reasons = {r["short_name"]: r["no_limit_reason"] for r in data["without_limit"]}
        self.assertIn("120 earlier scores", reasons["Young"])
        self.assertEqual(reasons["Err"], "The adaptive limit could not be calculated in this analysis.")
        self.assertIn("before adaptive limits existed", reasons["Pre"])
        self.assertEqual(reasons["Gap"], "The latest day could not be scored.")

    def test_small_answer_without_series_and_without_test_instruments(self):
        for i in range(20):
            save(f"CRYPTO:C{i}-USDT", f"Coin {i} / USDT", days={f"2026-{m:02d}-{d:02d}": [] for m in range(1, 10) for d in range(1, 28)})
        body = self.client.get("/api/today").get_data()
        self.assertLess(len(body), 20 * 1000)
        self.assertNotIn(b'"series"', body)
        with db.get_engine().connect() as conn:
            self.assertEqual(conn.execute(db.jobs.select()).all(), [])

    def test_real_analysis_of_the_test_instrument(self):
        from ml.pipelines.intelligence import run_intelligence
        with patch("ml.news.ingest.get_news_analysis_service", side_effect=FinBertUnavailable("forced")), patch("ml.correlation.correlate.semantic.similarities", return_value=None):
            result = run_intelligence("TEST:DEMO")
        row = self.today()["ranked"][0]
        current = result["adaptive"]["current"]
        self.assertEqual((row["score"], row["adaptive_limit"], row["triggers"], row["date"]), (current["score"], current["limit"], current["triggers"], current["date"]))
        self.assertEqual(row["ratio"], round(current["score"] / current["limit"], 4))
        self.assertEqual(row["unusual"], result["adaptive"]["verdict"]["state"].endswith("_unusual"))
        judged = {d["date"]: bool(svc.UNUSUAL_TRIGGERS & set(d["triggers"])) for d in result["adaptive"]["series"] if d["score"] is not None and d["limit"] is not None}
        self.assertEqual(svc.newest_runs()[0]["days"], judged)
        with patch.dict("os.environ", {"AVENTRA_ENABLE_SYNTHETIC_TEST_DATA": ""}):
            self.assertEqual(self.today()["analysed"], 0)


class PeerTests(TodayTestCase):
    def coins(self, unusual, total=10):
        names = ["Bitcoin", *(f"Coin{i}" for i in range(1, total))]
        for i, name in enumerate(names):
            save(f"CRYPTO:{'BTC' if i == 0 else f'C{i}'}-USDT", f"{name} / USDT", days={"2026-12-23": ["adaptive_limit"] if i in unusual else []})

    def test_sentences(self):
        for unusual, asset_unusual, wide, sentence in (
                ({0, 1, 2}, True, True, "3 of 10 analysed crypto assets were unusual on this day, so this may be a wider move."),
                ({0}, True, False, "Only Bitcoin was unusual among 10 analysed crypto assets."),
                ({0, 1}, True, False, "2 of 10 analysed crypto assets were unusual on this day."),
                (set(), False, False, "None of 10 analysed crypto assets was unusual on this day."),
                ({3}, False, False, "1 of 10 analysed crypto assets was unusual on this day, but not Bitcoin."),
                ({1, 2, 3, 4}, False, True, "4 of 10 analysed crypto assets were unusual on this day, but not Bitcoin.")):
            with self.subTest(unusual=unusual), store.begin() as conn:
                conn.execute(db.analysis_runs.delete())
            svc._runs.clear()
            self.coins(unusual)
            data = self.peers("CRYPTO:BTC-USDT")
            self.assertEqual((data["status"], data["compared"], data["unusual"], data["asset_unusual"], data["wider_move_possible"], data["sentence"]), ("ok", 10, len(unusual), asset_unusual, wide, sentence))
            self.assertNotIn("caused", json.dumps(data))
        self.assertEqual(data["limits"], {"min_assets": config.PEER_MIN_ASSETS, "wide_min": config.PEER_WIDE_MIN, "wide_share": config.PEER_WIDE_SHARE, "validated": False})

    def test_two_listings_of_a_coin_count_once(self):
        self.coins({0}, total=5)
        save("CRYPTO:CB-BTC-USD", "Bitcoin / USD", days={"2026-12-23": []}, at=NOW + timedelta(hours=1))
        save("CRYPTO:CG-bitcoin", "Bitcoin", symbol="BTC", days={"2026-12-23": []}, at=NOW + timedelta(hours=2))
        data = self.peers("CRYPTO:BTC-USDT")
        self.assertEqual((data["compared"], data["unusual"], data["asset_unusual"]), (5, 1, True))      # the requested listing speaks for its coin
        self.assertEqual(self.peers("CRYPTO:CB-BTC-USD")["unusual"], 0)

    def test_inverse_pairs_and_shared_isins_count_once(self):
        self.assertEqual(svc.asset_key({"instrument_id": "FX:USDINR", "asset_class": "forex", "symbol": "USDINR"}), svc.asset_key({"instrument_id": "FX:INRUSD", "asset_class": "forex", "symbol": "INRUSD"}))
        for i in range(5):
            save(f"XNSE:S{i}", f"Share {i}", "equity", isin=f"INE00000000{i}")
        save("XBOM:500000", "Share 0", "equity", isin="INE000000000")
        self.assertEqual(self.peers("XNSE:S1")["compared"], 5)

    def test_not_enough_assets_other_classes_and_other_days_do_not_count(self):
        self.coins(set(), total=4)
        save("FX:USDEUR", "US Dollar / Euro", "forex")
        save("CRYPTO:DAY-USDT", "Day / USDT", date="2026-12-22")
        data = self.peers("CRYPTO:BTC-USDT")
        self.assertEqual((data["status"], data["compared"], data["sentence"]), ("not_enough_assets", 4, "Not enough analysed assets to compare."))

    def test_missing_day_analysis_and_invalid_input(self):
        self.coins(set(), total=5)
        self.assertEqual(self.peers("CRYPTO:BTC-USDT", "2020-01-01")["status"], "no_data")
        self.assertEqual(self.peers("FX:USDINR")["status"], "not_analysed")
        self.assertEqual(self.peers("CRYPTO:BTC-USDT", "")["day"], "2026-12-23")
        for path, status in (("CRYPTO:BTC-USDT?day=23.12.2026", 400), ("CRYPTO:BTC-USDT?day=2026-13-40", 400), ("bad!id", 400), ("CRYPTO:NOPE-USDT", 404)):
            self.assertEqual(self.client.get(f"/api/today/peers/{path}").status_code, status, path)


class MissedSessionTests(unittest.TestCase):
    def missed(self, last, calendar, now, delay=12):
        return missed_sessions(last, calendar, delay, datetime.fromisoformat(now + "+00:00"))

    def test_round_the_clock(self):
        self.assertEqual(self.missed("2026-12-22", "24/7", "2026-12-24T11:59"), (0, None))      # 23 Dec closed twelve hours ago less one minute
        self.assertEqual(self.missed("2026-12-22", "24/7", "2026-12-24T12:00"), (1, "2026-12-23"))
        self.assertEqual(self.missed("2026-12-24", "24/7", "2026-12-24T12:00"), (0, None))

    def test_weekends_and_ecb_holidays(self):
        self.assertEqual(self.missed("2026-12-18", "24/5", "2026-12-21T20:00"), (0, None))      # Friday's rate on Monday
        self.assertEqual(self.missed("2026-12-24", "24/5", "2026-12-28T20:00"), (0, None))      # 25 Dec is a closing day
        self.assertEqual(self.missed("2027-03-25", "24/5", "2027-03-30T10:00"), (0, None))      # Good Friday and Easter Monday
        self.assertEqual(self.missed("2027-03-25", "24/5", "2027-03-31T12:00"), (1, "2027-03-30"))

    def test_exchange_sessions(self):
        self.assertEqual(self.missed("2026-12-24", "XNYS", "2026-12-28T12:00"), (0, None))      # closed on 25 Dec, then the weekend
        self.assertEqual(self.missed("2026-12-23", "XBOM", "2026-12-24T23:00")[0], 1)      # the session closed at 10:00 UTC


if __name__ == "__main__":
    unittest.main()
