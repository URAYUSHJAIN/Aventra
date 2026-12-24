"""EXP-04 harness: inserted anomalies are what the protocol says, and incremental scoring equals full recomputation."""
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from ml.anomaly.statistical import rolling_zscores
from ml.evaluation import controlled
from ml.evaluation.synthetic import inject
from ml.features.engineering import compute_features
from ml.fingerprint.baseline import compute_fingerprint


def crypto_bars(n=700, seed=3):
    rng = np.random.default_rng(seed)
    close = 100 * np.exp(np.cumsum(rng.standard_t(4, n) * 0.02))
    opening = np.r_[close[0], close[:-1]]
    return pd.DataFrame({"timestamp": pd.date_range("2022-01-01", periods=n, tz="UTC"), "open": opening, "high": np.maximum(opening, close) * (1 + rng.uniform(0.001, 0.03, n)),
                         "low": np.minimum(opening, close) * (1 - rng.uniform(0.001, 0.03, n)), "close": close, "volume": np.exp(rng.normal(10, 0.6, n))})


class PatternTests(unittest.TestCase):
    def setUp(self):
        self.bars = crypto_bars()

    def test_single_day_patterns_equal_the_exp03_injection(self):
        for ours, theirs in (("price_jump_up",) * 2, ("price_jump_down",) * 2, ("volume_spike",) * 2, ("range_spike", "volatility_spike"), ("combined",) * 2):
            changed = controlled.apply_pattern(self.bars, 500, ours, 0.02)
            expected = inject(self.bars, [500], [theirs], 0.02).iloc[:501]
            pd.testing.assert_frame_equal(changed, expected, check_dtype=False)

    def test_rows_before_the_onset_are_untouched_and_bars_stay_consistent(self):
        for kind, (_, _, days) in controlled.PATTERNS.items():
            for scale in controlled.SCALES:
                changed = controlled.apply_pattern(self.bars, 500, kind, 0.02, scale)
                self.assertEqual(len(changed), 500 + len(days))
                pd.testing.assert_frame_equal(changed.iloc[:500], self.bars.iloc[:500])
                tail = changed.iloc[500:]
                self.assertTrue((tail["low"] <= tail[["open", "close"]].min(axis=1) + 1e-9).all() and (tail["high"] >= tail[["open", "close"]].max(axis=1) - 1e-9).all())
                self.assertTrue((tail["low"] > 0).all())

    def test_drift_adds_the_stated_return_every_day(self):
        changed, sigma = controlled.apply_pattern(self.bars, 500, "drift_up", 0.02), 0.02
        own, new = self.bars["close"].pct_change().iloc[500:505], changed["close"].pct_change().iloc[500:505]
        np.testing.assert_allclose((1 + new) / (1 + own) - 1, 1.25 * sigma, rtol=1e-9)

    def test_close_only_classes_get_no_volume_or_range_anomalies(self):
        self.assertEqual(controlled.types_for(controlled.PROFILES["forex"]), ["price_jump_up", "price_jump_down", "drift_up", "drift_down", "run_up_reversal", "volatility_regime"])


class IncrementalScoringTests(unittest.TestCase):
    """The shortcut of scoring only the changed rows must not change any number."""

    def test_equals_full_recomputation(self):
        bars, bench = crypto_bars(), crypto_bars(seed=8)
        ctx = controlled.build_context("TEST:X", "crypto", bars, bench, 490, 595, include_lstm=False)
        for kind in controlled.PATTERNS:
            for t in (505, 560, 640):
                changed = controlled.apply_pattern(bars, t, kind, ctx.sigma)
                full = compute_features(changed, bench, ctx.profile)
                full_fp, _ = compute_fingerprint(full, ctx.feature_set["fingerprint"])
                fast = controlled.event_features(ctx, changed, t)
                for column in ctx.feature_set["detector"] + tuple(ctx.dims):
                    np.testing.assert_allclose(fast[column].loc[t:], full[column].iloc[t:], rtol=1e-6, atol=1e-9, err_msg=f"{kind} {column}")
                for name, z in controlled.event_fingerprint(ctx, fast, t).items():
                    np.testing.assert_allclose(z, full_fp[name].iloc[t:], rtol=1e-6, atol=1e-9, err_msg=f"{kind} {name}")
                np.testing.assert_allclose(rolling_zscores(fast.loc[t - 21:], ["return_1"]).loc[t:], rolling_zscores(full, ["return_1"]).iloc[t:], rtol=1e-6)

    def test_validation_stage_never_loads_test_rows(self):
        bars = crypto_bars()
        manifest = {"instruments": {"FX:TEST": {"sha1": "x"}}}
        with patch.object(controlled.research_data, "load_bars", return_value=bars), patch.object(controlled.research_data, "load_manifest", return_value=manifest), \
                patch.object(controlled, "EVENTS_PER_TYPE", 3), patch.object(controlled, "SCALES", (1.0,)):
            result = controlled.score_instrument("FX:TEST", "forex", 0, "validation", include_lstm=False)
        train_end, val_end = controlled.split_bounds(len(bars))
        self.assertEqual((result["rows"], len(result["clean"]), result["start"], result["end"]), (val_end, val_end, train_end, val_end))
        last_day = (result["events"]["onset"] + result["events"]["offset"]).max()
        self.assertTrue(last_day < val_end and result["events"]["onset"].min() >= train_end)

    def test_test_stage_needs_frozen_settings(self):
        with patch.object(controlled, "FROZEN_SETTINGS", controlled.FROZEN_SETTINGS.with_name("does_not_exist.json")):
            with self.assertRaises(SystemExit):
                controlled.main(["--segment", "test"])


if __name__ == "__main__":
    unittest.main()
