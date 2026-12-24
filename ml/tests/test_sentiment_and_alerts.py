"""Sentiment dynamics (hand-computed) and the storage of alerts. Offline."""
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

import pandas as pd
from sqlalchemy import inspect, update

from ml import config
from ml.adaptive import sentiment as st
from ml.data import db, migrate, store

AT = pd.Timestamp("2026-12-23T18:00:00Z")
ASSET = {"instrument_id": "MF-IN:1", "name": "Fund", "symbol": "1", "asset_class": "mutual_fund"}


def article(hours_ago: float, score: float | None = 0.5, **extra) -> dict:
    return {"headline": "h", "published_at": (AT - pd.Timedelta(hours=hours_ago)).isoformat(), "sentiment": None if score is None else {"sentiment_score": score}, **extra}


def news(items, status="ok", window_days=20):
    return {"status": status, "provider": "alpha_vantage_news", "fetched_at": AT.isoformat(), "items": items, "window_start": (AT - pd.Timedelta(days=window_days)).isoformat()}


class SentimentTests(unittest.TestCase):
    def test_polarity_halves_the_weight_every_24_hours(self):
        times = [AT, AT - pd.Timedelta(hours=24), AT - pd.Timedelta(hours=80)]
        self.assertAlmostEqual(st.polarity(times, [1.0, -1.0, -1.0], AT), (1 - 0.5) / 1.5)     # the 80-hour-old article is outside the window
        self.assertIsNone(st.polarity(times, [1.0, -1.0, -1.0], AT + pd.Timedelta(days=9)))

    def test_velocity_is_null_when_a_window_is_empty(self):
        a = st.build_sentiment(ASSET, news([article(1, 0.6)]), 0.1, 0.2)
        self.assertEqual((a["status"], a["polarity"], a["velocity_per_day"], a["articles_72h"]), ("ok", 0.6, None, 1))
        b = st.build_sentiment(ASSET, news([article(0, 0.6), article(24, 0.0)]), 0.1, 0.2)
        self.assertAlmostEqual(b["velocity_per_day"], 0.4)                                     # 0.6 * 1 / 1.5 - 0.0
        self.assertEqual(len(b["series"]), 14)
        self.assertEqual(b["series"][-1]["at"], b["as_of"])
        short = st.build_sentiment(ASSET, news([article(0, 0.6)], window_days=2), None, None)["series"]
        self.assertEqual([p["articles"] for p in short[-3:]], [None, 0, 1])                   # unknown before the covered period, not zero

    def test_volume_bins_limit_and_covered_period(self):
        items = [article(24 * d + 1) for d in range(1, 15)] + [article(h / 4) for h in range(5)]
        v = st.build_sentiment(ASSET, news(items), None, None)["volume"]
        self.assertEqual((v["bin_hours"], v["current"], v["baseline_mean"], v["baseline_bins"], v["limit"], v["spike"]), (24, 5, 1.0, 14, 5.0, True))
        self.assertEqual(st.volume_spike([AT] * 4, AT - pd.Timedelta(days=20), AT)["spike"], False)   # below the minimum of five articles
        self.assertEqual(st.volume_spike([AT], AT - pd.Timedelta(hours=30), AT)["bin_hours"], 3)
        self.assertEqual(st.volume_spike([AT], AT - pd.Timedelta(hours=10), AT)["status"], "insufficient_history")
        self.assertEqual(st.volume_spike([AT], None, AT)["status"], "insufficient_history")

    def test_checklist_keeps_missing_inputs_unknown(self):
        p = st.pump_pattern(2.0, None, True, 0.1)
        self.assertEqual((p["met"], p["of"], [c["met"] for c in p["conditions"]]), (2, 4, [True, None, True, False]))

    def test_states_without_usable_news(self):
        self.assertEqual(st.build_sentiment(ASSET, news([]), None, None)["status"], "no_relevant_news")
        self.assertEqual(st.build_sentiment(ASSET, news([article(200)]), None, None)["status"], "no_relevant_news")
        self.assertEqual(st.build_sentiment(ASSET, news([article(1, None)]), None, None)["status"], "unavailable")

    def test_only_the_searched_period_is_described(self):
        gone = "Live news provider unavailable; showing previously stored news."
        a = st.build_sentiment(ASSET, {**news([article(200)], "stale_cache"), "window_start": None, "message": gone}, None, None)
        self.assertEqual((a["status"], a["articles_72h"]), ("unavailable", None))
        self.assertNotIn("No relevant article", a["reason"])
        a = st.build_sentiment(ASSET, {**news([article(3)], "stale_cache"), "window_start": None, "message": gone}, None, None)
        self.assertEqual((a["status"], a["reason"], a["polarity"]), ("ok", gone, 0.5))                 # stored articles stay usable, the failure is stated
        a = st.build_sentiment(ASSET, news([article(200)], window_days=1), None, None)
        self.assertEqual((a["status"], a["articles_72h"]), ("no_relevant_news", None))
        self.assertEqual(a["reason"], "No relevant article between 22 Dec 2026, 18:00 UTC and 23 Dec 2026, 18:00 UTC, the period that was searched.")
        self.assertIn("last 72 hours", st.build_sentiment(ASSET, news([article(200)]), None, None)["reason"])
        old = {"headline": "n", "seen_at": (AT - pd.Timedelta(hours=100)).isoformat(), "sentiment": {"sentiment_score": 0.3}}
        base = {"searched_from": (AT - pd.Timedelta(hours=1)).isoformat(), "searched_to": AT.isoformat(), "items": [old]}
        closed = {"status": "unavailable", "message": "No source.", "items": [], "fetched_at": AT.isoformat()}
        with patch.object(st, "_gdelt", return_value={**base, "status": "ok"}):
            a = st.build_sentiment(ASSET, closed, None, None)
        self.assertEqual((a["status"], a["articles_72h"]), ("no_relevant_news", None))
        self.assertIn("between 23 Dec 2026, 17:00 UTC and 23 Dec 2026, 18:00 UTC", a["reason"])
        with patch.object(st, "_gdelt", return_value={**base, "status": "stale_cache", "message": "GDELT was last searched up to X."}):
            a = st.build_sentiment(ASSET, closed, None, None)
        self.assertEqual((a["status"], a["reason"]), ("unavailable", "GDELT was last searched up to X."))

    def test_gdelt_is_used_only_when_the_news_source_is_unavailable(self):
        found = {"status": "ok", "reason": None, "searched_from": (AT - pd.Timedelta(hours=5)).isoformat(), "searched_to": AT.isoformat(), "attribution": "Source: The GDELT Project",
                 "items": [{"headline": f"n{k}", "url": "https://x.test", "source": "x.test", "seen_at": (AT - pd.Timedelta(minutes=k)).isoformat(), "sentiment": {"sentiment_score": 0.3, "label": "positive"}}
                           for k in range(12)]}
        with patch.object(st, "_gdelt", return_value=found) as gdelt:
            st.build_sentiment(ASSET, news([article(1)]), None, None)
            gdelt.assert_not_called()
            a = st.build_sentiment(ASSET, {"status": "unavailable", "message": "No source.", "items": []}, None, None)
        self.assertEqual((a["status"], a["source"], a["polarity"], len(a["articles"]), a["articles_72h"]), ("ok", "gdelt_gal", 0.3, 10, 12))
        self.assertEqual(a["coverage"], {"from": found["searched_from"], "to": found["searched_to"]})
        self.assertEqual((a["attribution"], a["articles"][0]["headline"]), ("Source: The GDELT Project", "n0"))
        self.assertEqual(a["volume"]["status"], "insufficient_history")
        for context in (None, {"status": "unavailable", "reason": "GDELT_DISABLED", "message": "News context unavailable: switched off.", "items": []}):
            with patch.object(st, "_gdelt", return_value=context):
                a = st.build_sentiment(ASSET, {"status": "unavailable", "message": "No source.", "items": []}, None, None)
            self.assertEqual((a["status"], a["articles"], a["polarity"]), ("unavailable", [], None))
            self.assertIn(" ", a["reason"])       # a sentence, not a code


class AlertStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.patch = patch.object(config, "DB_PATH", Path(self.tmp.name) / "a.sqlite3")
        self.patch.start()
        migrate.upgrade()

    def tearDown(self):
        self.patch.stop()
        db.dispose_engines()
        self.tmp.cleanup()

    def save(self, *alerts, run="r1", iid="FX:USDINR", **kwargs):
        with store.begin() as conn:
            store._save_alerts(conn, iid, run, [{"alert_id": a, "trading_date": d, "is_current": c, "score": s} for a, d, c, s in alerts], **kwargs)

    def test_first_seen_is_kept_and_current_moves_on(self):
        self.save(("AL-1", "2026-12-22", True, 0.4))
        with store.begin() as conn:
            conn.execute(update(db.alerts).values(first_seen_at=store.now_utc() - timedelta(days=1)))
        first = store.get_alert("AL-1")["first_seen_at"]
        self.save(("AL-1", "2026-12-22", False, 0.5), ("AL-2", "2026-12-23", True, 0.6), run="r2")
        one = store.get_alert("AL-1")
        self.assertEqual((one["first_seen_at"], one["is_current"], one["score"]), (first, False, 0.5))
        self.assertEqual([a["alert_id"] for a in store.list_alerts()], ["AL-2", "AL-1"])
        self.save(run="r3")                                                   # the latest run raises nothing for its last day
        self.assertEqual([a["is_current"] for a in store.list_alerts()], [False, False])
        self.assertEqual(store.current_alerts_since(store.now_utc() - timedelta(days=9)), [])

    def test_current_alerts_come_before_a_long_history(self):
        self.save(("AL-NOW", "2026-12-23", True, 0.7))
        with store.begin() as conn:
            conn.execute(update(db.alerts).values(first_seen_at=store.now_utc() - timedelta(hours=5)))
        self.save(*[(f"AL-H{k:02d}", f"2026-11-{k + 1:02d}", False, 0.4) for k in range(20)], iid="FX:EURUSD")
        self.assertEqual([a["alert_id"] for a in store.list_alerts(limit=3)], ["AL-NOW", "AL-H19", "AL-H18"])
        self.assertEqual(store.latest_alert_key()[1], "AL-H19")                # the stream order is unchanged

    def test_alert_that_a_newer_run_no_longer_raises_is_marked(self):
        days = ("2026-12-21", "2026-12-22", "2026-12-23")
        self.save(("AL-0", "2025-01-01", False, 0.4), ("AL-1", days[0], False, 0.4), ("AL-2", days[1], False, 0.4), ("AL-3", days[2], True, 0.4))
        self.save(("AL-2", days[1], False, 0.4), run="r2", covered={days[0]: True, days[1]: True, days[2]: False})
        # AL-0 is outside the period of the new run; AL-1 is still triggered but beyond the 20 alerts of a run
        self.assertEqual({a["alert_id"]: a["withdrawn"] for a in store.list_alerts()}, {"AL-0": False, "AL-1": False, "AL-2": False, "AL-3": True})
        self.save(("AL-3", days[2], True, 0.5), run="r3", covered={d: True for d in days})
        self.assertFalse(store.get_alert("AL-3")["withdrawn"])

    def test_synthetic_alerts_are_hidden_by_default(self):
        self.save(("AL-T", "2026-12-23", True, 0.4), iid="TEST:DEMO")
        self.assertEqual((store.list_alerts(), store.latest_alert_key()), ([], None))
        self.assertEqual(len(store.list_alerts(include_test=True)), 1)

    def test_migration_downgrades_and_upgrades(self):
        from alembic import command
        self.assertIn("alerts", inspect(db.get_engine()).get_table_names())
        command.downgrade(migrate.alembic_config(), "0005")
        self.assertNotIn("alerts", inspect(db.get_engine()).get_table_names())
        migrate.upgrade()
        columns = {c["name"] for c in inspect(db.get_engine()).get_columns("alerts")}
        self.assertEqual(columns, {c.name for c in db.alerts.columns})


if __name__ == "__main__":
    unittest.main()
