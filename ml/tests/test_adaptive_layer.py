"""Adaptive layer: hand-computed values, no leakage, exact attribution, failure states. Offline."""
import json
import math
import os
import threading
import time
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

import numpy as np
import pandas as pd

from ml import config
from ml.adaptive import attribution as at
from ml.adaptive import layer
from ml.adaptive.deviation import MahalanobisBaseline, cosine_dissimilarity
from ml.adaptive.limits import LimitSettings, adaptive_limits, conformal_quantile, limit_from_quantile, trailing_rank
from ml.adaptive.regime import macro_at, regime_frame, regime_label, regime_position
from ml.adaptive.trajectory import TrajectoryMap
from ml.adaptive.vector import build_vector, ewma_standardised, ewma_volatility
from ml.anomaly.detectors import UnsupervisedDetector
from ml.anomaly.ensemble import combine
from ml.anomaly.statistical import statistical_scores
from ml.features.engineering import compute_features
from ml.features.sets import FEATURE_SETS
from ml.fingerprint.baseline import compute_fingerprint
from ml.tests.helpers import make_bars

INSTRUMENT = {"instrument_id": "TEST:X", "symbol": "X", "name": "Fixture asset", "asset_class": "equity", "calendar_code": "XBOM", "country": None}
NO_NEWS = {"status": "unavailable", "message": "News context unavailable: test.", "items": [], "fetched_at": "2026-01-01T00:00:00Z"}
START = 450


def context(bars: pd.DataFrame, start: int = START, set_name: str = "ohlcv", profile=None, benchmark=None) -> dict:
    """The pipeline's intermediate results with a fixed first scored row, so that future rows can be removed without moving the split."""
    spec = FEATURE_SETS[set_name]
    feats = compute_features(bars, benchmark, profile)
    fp, meta = compute_fingerprint(feats, spec["fingerprint"])
    stat = statistical_scores(feats, spec["statistical"])
    detector = UnsupervisedDetector("isolation_forest").fit(feats.iloc[:start], spec["detector"])
    forest = detector.score(feats)
    forest[:start] = np.nan
    ens = combine(pd.DataFrame({"statistical": stat["statistical_score"], "fingerprint": fp["fingerprint_score"], "isolation_forest": forest}))
    ens["_if"] = forest
    return {"feats": feats, "fp": fp, "dims": meta["dimensions"], "stat": stat, "ens": ens, "detector": detector, "feature_set": spec, "start": start,
            "escalation": {"alerts": []}, "build_ups": [None] * len(feats), "news": NO_NEWS}


def fake_assess(ctx):
    def assess(i):
        return {"event_id": f"EV-{i}", "anomaly": {"severity": ctx["ens"]["severity"].iloc[i] or "LOW"}, "risk": {"score": 1.0, "level": "LOW"}}
    return assess


def build(ctx, instrument=INSTRUMENT, **kwargs) -> dict:
    return layer.build_adaptive(instrument, **ctx, assess=fake_assess(ctx), **kwargs)


def shocked_bars(n=600, day=560):
    bars = make_bars(n, seed=11)
    bars.loc[day:, ["open", "high", "low", "close"]] *= 0.88
    bars.loc[day, "volume"] *= 6
    return bars


class HandComputedTests(unittest.TestCase):
    def test_conformal_quantile(self):
        self.assertEqual(conformal_quantile(range(1, 100), 0.02), 98)       # k = ceil(100 * 0.98) = 98
        self.assertEqual(conformal_quantile(range(1, 11), 0.2), 9)          # k = ceil(11 * 0.8) = 9
        self.assertEqual(conformal_quantile(range(1, 11), 0.02), 10)        # k = ceil(10.78) = 11 -> at most n

    def test_rank_counts_ties_half(self):
        self.assertEqual(trailing_rank([1.0, 2.0, 2.0, 3.0, 2.0], window=4, min_history=4)[4], (1 + 0.5 * 2) / 4)
        self.assertTrue(np.isnan(trailing_rank([1.0, 2.0, 3.0], window=4, min_history=3)[2]))

    def test_limit_scaling_floor_and_cap(self):
        s = LimitSettings(alpha=0.02, gain=0.15, floor=0.35, cap=0.9)
        self.assertAlmostEqual(limit_from_quantile(0.5, 1.0, s), 0.575)
        self.assertAlmostEqual(limit_from_quantile(0.5, -1.0, s), 0.425)
        self.assertEqual(limit_from_quantile(0.1, 1.0, s), 0.35)
        self.assertEqual(limit_from_quantile(0.89, 1.0, s), 0.9)
        self.assertGreater(limit_from_quantile(0.5, 0.0, s), 0.5)           # a score equal to the quantile does not reach the limit

    def test_regime_position_and_label(self):
        self.assertEqual([regime_position(r) for r in (0, .125, .25, .5, .75, .875, 1)], [-1, -.5, 0, 0, 0, .5, 1])
        self.assertEqual([regime_label(r) for r in (.24, .25, .74, .75, np.nan)], ["calm", "normal", "normal", "turbulent", "unknown"])

    def test_ewma_recursion_and_shift(self):
        r = np.array([0.01, -0.01, 0.02, 0.04])
        sigma = ewma_volatility(r, lam=0.9, warmup=2)
        self.assertTrue(np.isnan(sigma[0]))
        self.assertAlmostEqual(sigma[1], 0.01)
        self.assertAlmostEqual(sigma[2] ** 2, 0.9 * 1e-4 + 0.1 * 4e-4)
        with patch("ml.adaptive.vector.ewma_volatility", return_value=np.array([0.01, 0.02, 0.01, 0.5])):
            self.assertAlmostEqual(ewma_standardised(r)[3], 0.04 / 0.01)    # judged with yesterday's volatility

    def test_mahalanobis_two_by_two(self):
        base = MahalanobisBaseline(np.array([1.0, 0.0]), np.linalg.inv(np.array([[2.0, 1.0], [1.0, 2.0]])))
        parts = base.contributions(np.array([2.0, 1.0]))                    # d = (1, 1); S^-1 d = (1/3, 1/3)
        np.testing.assert_allclose(parts, [1 / 3, 1 / 3])
        self.assertAlmostEqual(base.distance(np.array([2.0, 1.0])), math.sqrt(2 / 3))

    def test_cosine_compares_the_mix_and_not_the_size(self):
        history = np.array([[1.0, 1.0], [-1.0, 1.0]])
        self.assertAlmostEqual(cosine_dissimilarity(np.array([5.0, -5.0]), history), 0.0)
        self.assertAlmostEqual(cosine_dissimilarity(np.array([3.0, 0.0]), history), 1 - 1 / math.sqrt(2))

    def test_macro_value_respects_the_publication_lag_and_age(self):
        series = pd.Series(np.arange(300.0), index=pd.date_range("2026-01-01", periods=300))
        last = series.index[-1]
        self.assertEqual(macro_at(series, last)["value"], 292.0)            # seven days earlier
        self.assertEqual(macro_at(series, last)["rank"], 1.0)
        self.assertEqual(macro_at(series, last + pd.Timedelta(days=21))["value"], 299.0)
        self.assertIsNone(macro_at(series, last + pd.Timedelta(days=22)))


class AttributionTests(unittest.TestCase):
    def test_additive_game_and_interaction(self):
        masks = at.coalitions(3)
        np.testing.assert_allclose(at.shapley_values(masks @ np.array([0.5, -0.2, 0.0]) + 0.1, 3), [0.5, -0.2, 0.0], atol=1e-12)
        np.testing.assert_allclose(at.shapley_values((masks[:, 0] & masks[:, 1]).astype(float), 3), [0.5, 0.5, 0.0], atol=1e-12)

    def test_percentages_total_exactly_one_hundred(self):
        rng = np.random.default_rng(1)
        for _ in range(200):
            p = at.percentages(rng.normal(size=rng.integers(1, 8)))
            self.assertEqual(sum(round(x * 10) for x in p), 1000)
        self.assertEqual(at.percentages([1, 1, 1]), [33.4, 33.3, 33.3])

    def test_negative_contribution_lowers(self):
        rows = at.ranked(["a", "b", "c"], ["A", "B", "C"], [0.2, -0.5, 0.0])
        self.assertEqual([(r["group"], r["effect"]) for r in rows], [("b", "lowers"), ("a", "raises")])

    def test_every_scored_day_adds_up_to_the_displayed_score(self):
        ctx = context(shocked_bars())
        rows = range(START, 600)
        found = at.explain_scores(rows, ctx["feats"], ctx["fp"], ctx["dims"], ctx["feature_set"]["fingerprint"], ctx["stat"], ctx["ens"], ctx["detector"], START)
        self.assertEqual(found[560]["status"], "ok")
        for i in rows:
            self.assertIn(found[i]["status"], {"ok", "nothing_to_attribute"})
            self.assertEqual(found[i]["score"], round(float(ctx["ens"]["anomaly_score"].iloc[i]), 4))
            if found[i]["status"] == "ok":
                self.assertAlmostEqual(found[i]["base"] + found[i]["sum_of_contributions"], found[i]["score"], places=3)
                self.assertEqual(sum(round(c["percent"] * 10) for c in found[i]["contributions"]), 1000)
            else:
                self.assertEqual(found[i]["contributions"], [])
                self.assertTrue(found[i]["reason"])

    def test_missing_component_and_missing_score(self):
        ctx = context(shocked_bars())
        ctx["ens"].loc[560, "_if"] = np.nan
        two = combine(pd.DataFrame({"statistical": ctx["stat"]["statistical_score"], "fingerprint": ctx["fp"]["fingerprint_score"], "isolation_forest": ctx["ens"]["_if"]}))
        ctx["ens"].loc[560, "anomaly_score"] = two["anomaly_score"].iloc[560]
        ctx["ens"].loc[561, "anomaly_score"] = np.nan
        found = at.explain_scores([560, 561], ctx["feats"], ctx["fp"], ctx["dims"], ctx["feature_set"]["fingerprint"], ctx["stat"], ctx["ens"], ctx["detector"], START)
        self.assertEqual((found[560]["status"], found[561]["status"]), ("ok", "not_scored"))

    def test_mismatch_is_reported_as_failed(self):
        self.assertEqual(at._view(0.9, np.array([0.0, 0.5]), ["return"], 1)["status"], "failed")


class LayerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = context(shocked_bars())
        cls.full = build(cls.ctx)

    def test_block_is_complete_and_serialisable(self):
        a = self.full
        json.dumps(a, allow_nan=False)
        self.assertEqual((a["status"], a["validated"], len(a["series"])), ("ok", False, 150))
        self.assertEqual(set(a), {"status", "reason", "version", "validated", "notice", "verdict", "current", "regime", "limit_method", "deviations", "trajectory", "series", "sentiment", "alerts"})
        method = a["limit_method"]
        self.assertEqual(method["adaptive_flags"] - method["only_adaptive"], method["fixed_flags"] - method["only_fixed"])
        self.assertEqual(a["regime"]["macro"]["status"], "not_available")
        self.assertEqual({m["name"]: m["status"] for m in a["deviations"]["metrics"]}, {"mahalanobis": "ok", "cosine": "ok", "vae": "disabled"})
        parts = a["deviations"]["mahalanobis_contributions"]
        self.assertAlmostEqual(sum(p["value"] for p in parts), a["deviations"]["metrics"][0]["value"] ** 2, places=2)

    def test_removing_future_rows_changes_nothing_earlier(self):
        cut = build(context(shocked_bars().iloc[:580]))
        self.assertEqual(self.full["series"][:130], cut["series"])
        self.assertEqual({a["alert_id"]: (a["triggers"], a["attribution"], a["path"], a["region"]) for a in cut["alerts"]},
                         {a["alert_id"]: (a["triggers"], a["attribution"], a["path"], a["region"]) for a in self.full["alerts"] if a["trading_date"] <= cut["current"]["date"]})
        self.assertEqual(self.full["trajectory"]["axes"], cut["trajectory"]["axes"])

    def test_a_shock_does_not_change_its_own_limit(self):
        plain, series = build(context(make_bars(600, seed=11)))["series"], self.full["series"]
        day = 560 - START
        for key in ("limit", "volatility_rank", "regime"):
            self.assertEqual(series[day][key], plain[day][key])
        self.assertGreater(series[day]["score"], plain[day]["score"])
        self.assertIn("adaptive_limit", series[day]["triggers"])

    def test_alert_of_the_shock_day(self):
        alert = next(a for a in self.full["alerts"] if a["alert_id"].endswith(self.full["series"][560 - START]["date"].replace("-", "")))
        self.assertEqual(alert["event_id"], "EV-560" if self.ctx["ens"]["is_anomaly"].iloc[560] else None)
        self.assertLessEqual(len(alert["path"]), 10)
        self.assertEqual(alert["path"][-1]["date"], alert["trading_date"])
        self.assertIn("above its adaptive limit", alert["narrative"])
        self.assertFalse(alert["is_current"] or alert["validated"])
        self.assertLessEqual(len(self.full["alerts"]), config.ALERTS_MAX)

    def test_escalation_alerts_only_on_the_first_day(self):
        date = self.full["series"][40]["date"]
        ups = [None] * 600
        ups[START + 40] = {"level": 1.2, "driver_label": "rising prices"}
        a = build({**self.ctx, "escalation": {"alerts": [{"date": date, "until": self.full["series"][45]["date"]}]}, "build_ups": ups})
        self.assertEqual([s["date"] for s in a["series"] if "escalation" in s["triggers"]], [date])
        alert = next(x for x in a["alerts"] if x["trading_date"] == date)
        self.assertIn({"name": "escalation", "label": "Build-up over several observations reached its alert limit", "value": 1.2, "limit": 1.0}, alert["triggers"])

    def test_missing_latest_input_is_not_scored_by_the_metrics(self):
        bars = shocked_bars()
        bars.loc[599, "volume"] = np.nan
        a = build(context(bars))
        self.assertEqual((a["series"][-1]["x"], a["series"][-1]["mahalanobis_percentile"]), (None, None))
        self.assertEqual([m["status"] for m in a["deviations"]["metrics"]][:2], ["not_scored", "not_scored"])
        ctx = context(shocked_bars())
        ctx["ens"].loc[599, ["anomaly_score", "_if"]] = np.nan
        a = build(ctx)
        self.assertEqual((a["verdict"]["state"], a["verdict"]["tone"], a["current"]["score"], a["current"]["score_status"]), ("not_scored", "neutral", None, "not_scored"))

    def test_flat_dimension_is_excluded_here_only(self):
        ctx = context(shocked_bars())
        ctx["feats"]["gap_pct"] = 0.0
        ctx["fp"][[f"{p}_gap_pct" for p in ("z", "median")]], ctx["fp"]["scale_gap_pct"] = 0.0, 1e-12
        a = build(ctx)
        self.assertEqual(a["deviations"]["excluded_dimensions"], ["gap_pct"])
        self.assertEqual(a["status"], "ok")
        self.assertIsNotNone(a["series"][-1]["x"])

    def test_missing_benchmark_and_yields(self):
        self.assertNotIn("relative_return", self.ctx["dims"])
        rng = np.random.default_rng(3)
        value = 4 + np.cumsum(rng.normal(0, 0.04, 600))
        ts = pd.date_range("2023-01-02", periods=600, freq="B", tz="UTC")
        bars = pd.DataFrame({"timestamp": ts, "open": np.nan, "high": np.nan, "low": np.nan, "close": value, "volume": np.nan})
        a = build(context(bars, set_name="yield", profile={"value_kind": "yield", "calendar": "24/5", "timezone": "UTC"}))
        self.assertEqual(a["status"], "ok")
        self.assertIsNotNone(a["regime"]["volatility_rank"])
        self.assertIsNotNone(a["current"]["ewma_return_z"])

    def test_short_history_and_unexpected_error_are_typed(self):
        a = build(context(make_bars(240, seed=2), start=200))               # short, but enough for limits; the metrics have too few days
        self.assertEqual((a["status"], a["trajectory"]["status"]), ("ok", "ok"))
        self.assertEqual({m["status"] for m in a["deviations"]["metrics"]}, {"insufficient_history", "disabled"})
        with patch.object(layer, "LimitSettings", lambda **k: LimitSettings(min_history=10_000)):
            a = build(self.ctx)
        self.assertEqual((a["status"], "verdict" in a), ("insufficient_history", False))
        self.assertIn("10000", a["reason"])
        with patch.object(layer, "regime_frame", side_effect=RuntimeError("secret detail")), self.assertLogs("ml.adaptive.layer", "ERROR"):
            a = build(self.ctx)
        self.assertEqual((a["status"], a["reason"]), ("failed", "internal_error"))

    def test_open_day_is_marked(self):
        date = self.full["current"]["date"]
        now = datetime.fromisoformat(date + "T12:00:00").replace(tzinfo=timezone.utc)
        a = build(self.ctx, {**INSTRUMENT, "calendar_code": "24/7"}, now=now)
        self.assertTrue(a["current"]["in_progress"])
        self.assertTrue(a["verdict"]["detail"].endswith("The day is still in progress."))
        self.assertFalse(build(self.ctx, now=now)["current"]["in_progress"])

    def test_verdict_templates(self):
        def verdict(state, regime, score=0.2, limit=0.4):
            return layer.build_verdict("Ethereum", state, regime, 0.9, 250, score, limit, 2, False, False)
        self.assertEqual(verdict("calm_usual", "normal")["headline"], "Nothing unusual: Ethereum is behaving normally.")
        self.assertEqual(verdict("calm_unusual", "calm")["headline"], "Unusual for Ethereum, in an otherwise calm period.")
        self.assertEqual(verdict("calm_unusual", "normal")["headline"], "Unusual for Ethereum, in a normal period.")
        self.assertEqual(verdict("turbulent_usual", "turbulent")["tone"], "warning")
        self.assertIn("but above the fixed threshold", verdict("turbulent_usual", "turbulent", 0.7, 0.75)["detail"])
        self.assertEqual(layer.day_state(0.1, 0.75, False), "turbulent_usual")
        self.assertEqual(layer.day_state(0.1, float("nan"), True), "calm_unusual")

    def test_close_numbers_are_shown_apart(self):
        self.assertEqual(layer.al.pair(0.4502, 0.4498), ("0.4502", "0.4498"))
        self.assertEqual(layer.al.pair(0.452, 0.45), ("0.452", "0.450"))
        self.assertEqual(layer.al.pair(0.6502, 0.35), ("0.65", "0.35"))

    def test_flagged_or_escalating_day_is_never_called_normal(self):
        ctx = context(make_bars(600, seed=3))
        ctx["ens"].loc[599, "anomaly_score"] = 0.7
        with patch.object(layer, "LimitSettings", lambda **k: LimitSettings(**{"floor": 0.8, **k})):      # the asset's own limit is above the fixed one
            verdict = build(ctx)["verdict"]
        self.assertEqual((verdict["state"], verdict["tone"]), ("flagged_fixed_only", "elevated"))
        self.assertEqual(verdict["headline"], "Flagged by the fixed limit, but within Fixture asset's own adjusted range.")
        date = self.full["current"]["date"]
        for alert_from in (date, self.full["series"][-3]["date"]):                                        # first day and a later day of the same alert
            ups = [None] * 600
            ups[599] = {"stage": "alert", "level": 1.2, "driver_label": "rising prices", "started": "2025-12-01"}
            a = build({**context(make_bars(600, seed=3)), "escalation": {"alerts": [{"date": alert_from, "until": date}]}, "build_ups": ups})
            self.assertEqual((a["verdict"]["state"], a["verdict"]["tone"]), ("escalation_alert", "elevated"))
            self.assertEqual(a["verdict"]["headline"], "No single unusual day, but unusual behaviour has built up since 1 Dec 2025.")

    def test_state_priority(self):
        self.assertEqual(layer.day_state(0.7, 0.5, True, fixed=True, escalating=True), "calm_unusual")
        self.assertEqual(layer.day_state(0.7, 0.9, False, fixed=True, escalating=True), "flagged_fixed_only")
        self.assertEqual(layer.day_state(0.2, 0.9, False, fixed=False, escalating=True), "escalation_alert")
        self.assertEqual(layer.day_state(float("nan"), 0.9, False, fixed=False, escalating=True), "not_scored")

    def test_missing_metrics_are_stated_and_never_positive(self):
        bars = make_bars(600, seed=3)
        bars.loc[599, "volume"] = np.nan
        verdict = build(context(bars))["verdict"]
        self.assertEqual((verdict["state"], verdict["tone"]), ("calm_usual", "neutral"))
        self.assertIn("Deviation metrics could not be evaluated today.", verdict["detail"])
        self.assertNotIn("Nothing unusual", verdict["headline"])

    def test_constant_series_is_not_described_as_a_missing_signal(self):
        bars = make_bars(600, seed=3)
        bars[["open", "high", "low", "close"]], bars["volume"] = 100.0, 1000.0
        a = build(context(bars))
        self.assertEqual(a["status"], "ok")
        for metric in a["deviations"]["metrics"][:2]:
            self.assertEqual(metric["status"], "not_scored")
            self.assertIn("constant", metric["note"])
            self.assertNotIn("missing", metric["note"])
        with patch.dict(os.environ, {"AVENTRA_VAE": "1"}):
            vae = build(context(bars))["deviations"]["metrics"][2]
        self.assertEqual((vae["status"], "constant" in vae["note"]), ("not_scored", True))

    def test_macro_context_states(self):
        series = pd.Series(np.linspace(0, 1, 2000), index=pd.date_range(end=self.ctx["feats"]["trading_date"].iloc[-1], periods=2000))
        us = {**INSTRUMENT, "instrument_id": "XNAS:X", "country": "US"}
        with patch.dict(os.environ, {"AVENTRA_MACRO": "1"}):
            with patch("ml.providers.reference_rates.fetch_ciss", return_value=series) as fetch:
                macro = build(self.ctx, us)["regime"]["macro"]
                fetch.assert_called_once_with("US")
            self.assertEqual((macro["status"], macro["rank"], macro["used_in_limit"], macro["attribution"]), ("ok", 1.0, False, "Source: ECB"))
            with patch("ml.providers.reference_rates.fetch_ciss", side_effect=OSError("down")), self.assertLogs("ml.adaptive.regime", "WARNING"):
                a = build(self.ctx, us)
            self.assertEqual((a["status"], a["regime"]["macro"]["status"], a["regime"]["macro"]["value"]), ("ok", "unavailable", None))
            answered = threading.Event()      # the service stays silent until the analysis is done, however slow the computer is
            try:
                with patch("ml.providers.reference_rates.fetch_ciss", side_effect=lambda area: answered.wait(60)), patch.object(config, "MACRO_WAIT_SECONDS", 0.0):
                    self.assertIn("in time", build(self.ctx, us)["regime"]["macro"]["reason"])
            finally:
                answered.set()
        self.assertEqual(build(self.ctx, us)["regime"]["macro"]["status"], "disabled")

    def test_ciss_csv_is_parsed_in_date_order(self):
        import requests
        from ml.data import cache
        from ml.providers import http
        from ml.providers.base import MalformedResponse
        from ml.providers.reference_rates import fetch_ciss

        def answer(text):
            r = requests.Response()
            r.status_code, r._content = 200, text.encode()
            return r
        cache.invalidate("ciss:")
        http.reset_state()
        with patch("ml.providers.http._log_call"):
            with patch("requests.request", return_value=answer("TIME_PERIOD,OBS_VALUE\n2026-12-18,0.2\n2026-12-17,0.1\n")):
                self.assertEqual(list(fetch_ciss("U2")), [0.1, 0.2])
            with patch("requests.request", return_value=answer("a,b\n1,2\n")), self.assertRaises(MalformedResponse):
                fetch_ciss("US")
        cache.invalidate("ciss:")

    def test_macro_moves_the_limit_only_with_a_weight(self):
        ups = np.ones(600)
        self.assertTrue(regime_frame(self.ctx["feats"], ups, 0.0).equals(regime_frame(self.ctx["feats"])))
        moved = regime_frame(self.ctx["feats"], ups, 0.25)["position"]
        np.testing.assert_allclose(moved, np.clip(regime_frame(self.ctx["feats"])["position"] + 0.25, -1, 1))


class VaeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            import torch  # noqa: F401
        except ImportError:
            raise unittest.SkipTest("PyTorch is not installed")
        from ml.adaptive.vae import fit_vae
        rng = np.random.default_rng(4)
        factor = rng.normal(size=(300, 1))
        cls.train = np.hstack([factor, factor * 0.8, -factor, rng.normal(size=(300, 1))]) + rng.normal(0, 0.2, (300, 4))
        cls.fit = staticmethod(lambda **p: fit_vae(cls.train, list("abcd"), {"epochs": 8, **p}))
        cls.model = cls.fit()

    def test_deterministic_and_global_random_state_untouched(self):
        import torch
        torch.manual_seed(7)
        before = torch.random.get_rng_state()
        again = self.fit()
        self.assertTrue(torch.equal(before, torch.random.get_rng_state()))
        for name, weight in self.model.weights.items():
            np.testing.assert_array_equal(weight, again.weights[name])
        np.testing.assert_array_equal(self.model.errors(self.train), self.model.errors(self.train))

    def test_kl_term_and_outlier(self):
        self.assertGreater(self.model.training["kl"], 0)
        errors = self.model.errors(np.vstack([self.train, [[6.0, -6.0, 6.0, 0.0]]]))
        self.assertGreater(errors[-1], np.quantile(errors[:-1], 0.99))
        self.assertEqual(self.model.encode(self.train)[1].shape, (300, 2))
        self.assertTrue(np.isnan(self.model.errors(np.array([[1.0, np.nan, 0.0, 0.0]])))[0])

    def test_artifact_is_reused_and_refitted_when_parameters_change(self):
        import tempfile
        from pathlib import Path
        ctx = context(shocked_bars())
        vectors, meta = build_vector(ctx["feats"], ctx["fp"], ctx["dims"], START)
        args = ("k", vectors, meta["complete"], ctx["feats"]["trading_date"], START, "fixture")
        small = {**config.VAE_PARAMS, "epochs": 2}
        with tempfile.TemporaryDirectory() as tmp, patch.object(config, "ARTIFACT_DIR", Path(tmp)), patch.object(config, "VAE_PARAMS", small):
            _, first = layer.fit_or_load_vae(*args)
            _, second = layer.fit_or_load_vae(*args)
            self.assertEqual((first["loaded_from_artifact"], second["loaded_from_artifact"]), (False, True))
            with patch.object(config, "VAE_PARAMS", {**small, "epochs": 3}):
                self.assertFalse(layer.fit_or_load_vae(*args)[1]["loaded_from_artifact"])
            with patch.dict(os.environ, {"AVENTRA_VAE": "1"}):
                a = build(ctx)
            self.assertEqual(a["deviations"]["metrics"][2]["status"], "ok")
            self.assertEqual(a["deviations"]["vae_model"]["latent"], 2)

    def test_failure_and_short_history_leave_the_other_metrics(self):
        ctx = context(shocked_bars())
        with patch.dict(os.environ, {"AVENTRA_VAE": "1"}):
            with patch.object(layer, "fit_or_load_vae", side_effect=ImportError("torch")), self.assertLogs("ml.adaptive.layer", "ERROR"):
                metrics = build(ctx)["deviations"]["metrics"]
            self.assertEqual([m["status"] for m in metrics], ["ok", "ok", "failed"])
            with patch.object(config, "VAE_PARAMS", {**config.VAE_PARAMS, "min_rows": 5000}):
                self.assertEqual(build(ctx)["deviations"]["metrics"][2]["status"], "insufficient_history")


class TrajectoryTests(unittest.TestCase):
    def test_axes_region_and_visible_share(self):
        rng = np.random.default_rng(9)
        train = rng.normal(size=(500, 3)) * [1.5, 1.0, 0.1]
        fitted = TrajectoryMap.fit(train, ["return_1", "range_pct", "log_volume"])
        self.assertTrue(fitted.labels[0].startswith("Return"))
        self.assertTrue(all(axis[np.abs(axis).argmax()] > 0 for axis in fitted.axes))
        inside = fitted.project(train)
        self.assertAlmostEqual(1 - inside["outside"].mean(), 0.95, delta=0.01)
        hidden = fitted.project(fitted.mean + np.array([[0.0, 0.0, 5.0]]))
        self.assertLess(hidden["plane_share"][0], 0.1)


if __name__ == "__main__":
    unittest.main()
