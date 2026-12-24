"""EXP-04/EXP-05 analysis code: metrics against hand-computed or library values, and an end-to-end run on synthetic series."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd
from scipy.stats import binom
from sklearn.metrics import average_precision_score

from ml.evaluation import controlled, controlled_report as cr, known_events as ke
from ml.temporal.escalation import alarm_threshold
from ml.tests.test_controlled_evaluation import crypto_bars

DESIGN = {"method": "cusum", "k": 0.5, "clip": 3.0, "cap": 10.0, "channels": None}
SETTINGS = {"ensemble": {c: {"weights": {"statistical": 0.4, "fingerprint": 0.3, "isolation_forest": 0.1, "lof": 0.2}, "aggregator": "top2"} for c in cr.CLASSES}, "escalation": DESIGN, "budget": cr.BUDGET}


def scored(iid: str, asset_class: str, segment: str, seed: int, per_type: int = 4) -> dict:
    """score_instrument() on synthetic bars instead of the snapshot."""
    bars = crypto_bars(seed=seed)
    if asset_class != "crypto":
        bars[["open", "high", "low", "volume"]] = np.nan
    manifest = {"instruments": {iid: {"sha1": "x"}}}
    with patch.object(controlled.research_data, "load_bars", side_effect=lambda i, **_: bars if i == iid else crypto_bars(seed=99)), \
            patch.object(controlled.research_data, "load_manifest", return_value=manifest), patch.object(controlled, "EVENTS_PER_TYPE", per_type):
        return controlled.score_instrument(iid, asset_class, seed, segment, include_lstm=True)


class MetricTests(unittest.TestCase):
    def test_average_precision_equals_scikit_learn_with_weights_and_ties(self):
        rng = np.random.default_rng(0)
        for decimals in (1, 8):                                  # one decimal forces many ties
            s, y, w = np.round(rng.random(400), decimals), rng.random(400) < 0.2, rng.random(400) + 0.1
            self.assertAlmostEqual(cr.average_precision(s, y, w), average_precision_score(y, s, sample_weight=w), places=12)

    def test_single_day_pr_auc_does_not_depend_on_the_number_of_inserted_anomalies(self):
        rng = np.random.default_rng(1)
        clean, events = rng.normal(0, 1, 300), rng.normal(2, 1, 50)
        self.assertAlmostEqual(cr.single_day_metrics(events, clean)["pr_auc"], cr.single_day_metrics(np.tile(events, 4), clean)["pr_auc"], places=12)

    def test_threshold_never_exceeds_the_alarm_budget(self):
        rng = np.random.default_rng(2)
        for s in (rng.random(183), np.round(rng.random(183), 1), np.r_[np.zeros(170), np.ones(13)]):
            self.assertLessEqual((s >= alarm_threshold(s, 0.02)).mean(), 0.02)

    def test_two_channels_share_the_budget(self):
        rng = np.random.default_rng(3)
        s = [rng.random(1000), rng.random(1000)]
        self.assertLessEqual(cr.alarms(s, cr.thresholds(s)).mean(), 0.02)

    def test_event_hits_and_delay(self):
        rows = pd.DataFrame({"event": [0, 0, 0, 1, 1, 1], "kind": ["drift_up"] * 6, "onset": [10] * 3 + [20] * 3, "offset": [0, 1, 2] * 2})
        hits = cr.event_hits(rows, np.array([False, True, True, False, False, False]))
        self.assertEqual(hits["hit"].tolist(), [True, False])
        self.assertEqual(hits["delay"].iloc[0], 2)

    def test_chance_level_is_the_share_of_blocks_with_an_alarm(self):
        self.assertAlmostEqual(cr.chance_level(np.array([0, 0, 1, 0, 0, 0], bool), 2), 2 / 5)

    def test_holm(self):
        adjusted = cr.holm({"a": 0.01, "b": 0.04, "c": 0.03})
        self.assertAlmostEqual(adjusted["a"], 0.03)
        self.assertAlmostEqual(adjusted["c"], 0.06)
        self.assertAlmostEqual(adjusted["b"], 0.06)

    def test_aggregators(self):
        d = np.array([[0.2, 0.8, np.nan, 0.5]])
        self.assertAlmostEqual(cr.aggregate(d, "mean")[0], 0.5)
        self.assertAlmostEqual(cr.aggregate(d, "top2")[0], 0.65)
        self.assertAlmostEqual(cr.aggregate(d, "max")[0], 0.8)

    def test_weight_grid_covers_the_simplex(self):
        grid = cr.weight_grid()
        self.assertEqual(len(grid), 286)
        np.testing.assert_allclose(grid.sum(axis=1), 1.0)


class EndToEndTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = {(iid, seg): scored(iid, asset_class, seg, seed) for iid, asset_class, seed in (("C:1", "crypto", 3), ("F:1", "forex", 4), ("M:1", "mutual_fund", 5)) for seg in ("validation", "test")}

    def test_event_paths_equal_the_path_over_the_whole_changed_series(self):
        for iid in ("C:1", "F:1"):
            ins = cr.Instrument(self.raw[(iid, "test")])
            rows = ins.family("several_days")
            fitted, _ = ins.monitor(DESIGN, "z_")
            fast = ins.event_paths(DESIGN, "z_", rows)
            for event in rows["event"].unique()[:8]:
                at = (rows["event"] == event).to_numpy()
                onset = int(rows.loc[at, "onset"].iloc[0])
                columns = [f"z_{d}" for d in ins.dims]
                full = fitted.path(pd.concat([ins.clean[columns].iloc[:onset], rows.loc[at, columns]], ignore_index=True))
                np.testing.assert_allclose(fast[at], full[onset:], atol=1e-9)

    def test_validation_days_get_identical_scores_in_both_stages(self):
        test, validation = cr.Instrument(self.raw[("C:1", "test")]), cr.Instrument(self.raw[("C:1", "validation")])
        cr.check_same_detectors(test, validation)
        changed = dict(self.raw[("C:1", "validation")])
        changed["clean"] = changed["clean"].assign(lof_raw=changed["clean"]["lof_raw"] + 0.1)
        with self.assertRaises(ValueError):
            cr.check_same_detectors(test, cr.Instrument(changed))

    def test_calibration_and_report_run_and_keep_their_invariants(self):
        sample = {"crypto": ["C:1"], "forex": ["F:1"], "mutual_fund": ["M:1"]}
        manifest = {"sample": sample, "cutoff": "x", "study_start": "x", "instruments": {i: {"sha1": "x"} for i in ("C:1", "F:1", "M:1")}}
        with tempfile.TemporaryDirectory() as folder, patch.object(cr.research_data, "load_manifest", return_value=manifest), patch.object(cr, "BOOTSTRAP", 50), \
                patch.object(cr.research_data, "load_bars", side_effect=lambda iid, **_: crypto_bars()), \
                patch.object(cr, "DESIGN_GRID", [DESIGN, {**DESIGN, "k": 1.0}]), patch.object(cr.Instrument, "load", lambda iid, segment: cr.Instrument(self.raw[(iid, segment)])), \
                patch.object(controlled, "FROZEN_SETTINGS", Path(folder) / "frozen.json"):
            settings = cr.calibrate([cr.Instrument(self.raw[(i, "validation")]) for i in ("C:1", "F:1", "M:1")])
            (Path(folder) / "frozen.json").write_text(json.dumps(settings), encoding="utf-8")
            result = cr.report(settings)
            text = cr.markdown(result)
        for cls in cr.CLASSES:
            self.assertAlmostEqual(sum(settings["ensemble"][cls]["weights"].values()), 1.0)
            self.assertGreaterEqual(settings["ensemble"][cls]["validation_pr_auc"], settings["ensemble"][cls]["validation_pr_auc_default"] - 0.05)
            for name in cr.DETECTORS:
                block = result["summary"][cls]["detectors"][name]
                for value in (block["false_alarm_rate"]["mean"], block["single_day"]["recall"]["mean"], block["several_days"]["recall"]["mean"]):
                    self.assertTrue(0 <= value <= 1)
        self.assertIsNone(result["summary"]["crypto"]["detectors"]["two_channel"]["single_day"]["pr_auc"]["mean"])
        self.assertIn("volume_spike", result["summary"]["crypto"]["detectors"]["statistical"]["recall_by_type"])
        self.assertNotIn("volume_spike", result["summary"]["forex"]["detectors"]["statistical"]["recall_by_type"])
        self.assertIn("## Explanations", text)
        json.dumps(result)

    def test_volatility_shift_compares_test_with_validation(self):
        returns = np.tile([0.01, -0.01], 500)
        returns[850:] *= 2                                                       # 1000 rows: validation 700-849, test 850-999
        bars = pd.DataFrame({"close": 100 * np.cumprod(1 + returns)})
        with patch.object(cr.research_data, "load_bars", return_value=bars):
            shift = cr.volatility_shift(["C:1"])
        self.assertAlmostEqual(shift["median_ratio_test_to_validation"], 2.0, places=2)
        self.assertEqual(shift["share_higher_in_test"], 1.0)


class DocumentedEventTests(unittest.TestCase):
    def test_as_of_rows_stop_one_observation_after_the_event(self):
        bars = pd.DataFrame({"timestamp": pd.bdate_range("2015-01-01", "2024-12-31", tz="UTC"), "close": 1.0})
        rows, at = ke.as_of_rows(bars, "2023-07-01")             # a Saturday: the first observation is the following Monday
        self.assertEqual(str(rows["timestamp"].iloc[at].date()), "2023-07-03")
        self.assertEqual(len(rows), at + ke.WINDOW)
        self.assertGreaterEqual(rows["timestamp"].iloc[0], pd.Timestamp("2018-07-01", tz="UTC"))

    def test_indian_session_keeps_its_date(self):
        bars = pd.DataFrame({"timestamp": pd.to_datetime(["2024-05-31 03:45", "2024-06-03 03:45", "2024-06-04 03:45", "2024-06-05 03:45"], utc=True), "close": 1.0})
        rows, at = ke.as_of_rows(bars, "2024-06-04")
        self.assertEqual(str(rows["timestamp"].iloc[at].date()), "2024-06-04")

    def test_poisson_binomial_equals_the_binomial_for_equal_probabilities(self):
        for hits in (0, 1, 4, 10):
            self.assertAlmostEqual(ke.at_least([0.1] * 10, hits), binom.sf(hits - 1, 10, 0.1), places=12)

    def test_outcome_uses_only_the_event_window_and_the_days_before(self):
        flags = np.zeros(100, bool)
        flags[[10, 93]] = True
        out = ke._outcome(flags, 92, 87)
        self.assertEqual((out["hit"], out["delay"], out["early"]), (True, 1, False))
        self.assertAlmostEqual(out["alarm_rate"], 1 / 87)
        self.assertAlmostEqual(out["chance"], 2 / 86)


if __name__ == "__main__":
    unittest.main()
