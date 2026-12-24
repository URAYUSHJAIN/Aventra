"""Temporal escalation: hand-computed accumulation, start of a build-up, no leakage, missing channels."""
import unittest

import numpy as np
import pandas as pd

from ml import config
from ml.temporal.escalation import EscalationMonitor, accumulate, alarm_threshold, available_channels, channel_matrix, describe, onset_position, stage


def quiet(n=400, seed=0, dims=("return_1", "log_volume", "range_pct")):
    rng = np.random.default_rng(seed)
    return pd.DataFrame({f"z_{d}": rng.normal(0, 1, n) for d in dims})


class AccumulationTests(unittest.TestCase):
    def test_cusum_hand_computed(self):
        x = np.array([[1.0], [1.0], [-2.0], [3.0], [np.nan], [3.0]])
        path = accumulate(x, np.zeros(1), k=0.5, cap=4.0)[:, 0]
        # 0.5, 1.0, max(0, -1.5) = 0, 2.5, missing keeps 2.5, 2.5 + 2.5 = 5 capped at 4
        np.testing.assert_allclose(path, [0.5, 1.0, 0.0, 2.5, 2.5, 4.0])

    def test_ewma_hand_computed(self):
        np.testing.assert_allclose(accumulate(np.array([[1.0], [1.0]]), np.zeros(1), k=0.25, cap=9, method="ewma")[:, 0], [0.25, 0.4375])

    def test_start_state_continues_the_path(self):
        x = np.random.default_rng(1).normal(0, 1, (50, 2))
        whole = accumulate(x, np.zeros(2), 0.5, 10)
        np.testing.assert_allclose(accumulate(x[30:], whole[29], 0.5, 10), whole[30:])

    def test_onset_is_the_row_after_the_last_zero(self):
        path = np.array([0.0, 0.5, 0.0, 0.5, 1.0, 1.5])
        self.assertEqual(onset_position(path, 5), 3)
        self.assertEqual(onset_position(path, 1), 1)
        self.assertEqual(onset_position(np.array([0.2, 0.4]), 1), 0)      # never at zero: the build-up is as old as the data

    def test_alarm_threshold_respects_the_budget(self):
        scores = np.arange(100, dtype=float)
        threshold = alarm_threshold(scores, 0.02)
        self.assertEqual(int((scores >= threshold).sum()), 2)
        tied = np.array([1.0] * 10 + [0.0] * 90)                          # ten tied maxima do not fit a 2 % budget → no alarm at all
        self.assertEqual(int((tied >= alarm_threshold(tied, 0.02)).sum()), 0)


class ChannelTests(unittest.TestCase):
    def test_directions(self):
        z = pd.DataFrame({"z_return_1": [2.0, -3.0]})
        np.testing.assert_allclose(channel_matrix(z, ["price_up", "price_down", "price_swings", "volume_up"]), [[2, -2, 2, np.nan], [-3, 3, 3, np.nan]])
        self.assertEqual(available_channels(z), ["price_up", "price_down", "price_swings"])

    def test_close_only_series_has_no_volume_channel(self):
        monitor = EscalationMonitor().fit(quiet(dims=("return_1",)))
        self.assertEqual(monitor.names, ["price_up", "price_down", "price_swings"])

    def test_too_little_history_is_refused(self):
        with self.assertRaises(ValueError):
            EscalationMonitor().fit(quiet(30))


class MonitorTests(unittest.TestCase):
    def setUp(self):
        self.past = quiet(600)
        self.monitor = EscalationMonitor().fit(self.past)

    def test_alert_rate_holds_on_the_fitting_rows(self):
        self.assertLessEqual((self.monitor.run(self.past)["level"] >= 1).mean(), config.ESCALATION_ALERT_RATE + 1e-9)

    def test_gradual_build_up_is_found_with_driver_and_start(self):
        future = quiet(40, seed=5)
        future.loc[20:25, "z_return_1"] = 1.9                              # six moderately high days, each below the usual 3-sigma view
        default = self.monitor.run(future)                                 # production settings: raises the alert on the price channels
        self.assertGreaterEqual(default["level"].iloc[25], 1.0)
        self.assertIn(default["driver"].iloc[25], {"price_up", "price_swings"})
        result = EscalationMonitor(method="cusum", k=0.5, clip=3.0, cap=10.0).fit(self.past).run(future)
        self.assertGreaterEqual(result["level"].iloc[25], 1.0)
        self.assertEqual(result["driver"].iloc[25], "price_up")
        self.assertLessEqual(abs(int(result["onset"].iloc[25]) - 20), 3)
        view = describe(result.iloc[25], pd.date_range("2026-01-01", periods=40))
        self.assertEqual(view["stage"], "alert")
        self.assertIn("rising prices", view["explanation"])
        self.assertNotIn("predict", view["explanation"])

    def test_single_extreme_day_is_not_an_escalation(self):
        future = quiet(40, seed=5) * 0.3
        future.loc[20, "z_return_1"] = 25.0
        self.assertTrue((self.monitor.run(future)["level"] < 1).all())

    def test_no_leakage(self):
        z = quiet(300, seed=9)
        pd.testing.assert_frame_equal(self.monitor.run(z).iloc[:200], self.monitor.run(z.iloc[:200]))

    def test_one_unusual_day_is_not_described_as_a_build_up(self):
        dates = pd.date_range("2024-01-01", periods=10)
        row = {"position": 5, "onset": 5, "level": 0.6, "driver": "price_down"}
        self.assertEqual(describe(row, dates)["stage"], "quiet")
        self.assertEqual(describe({**row, "onset": 4}, dates)["stage"], "building")
        self.assertEqual(describe({**row, "level": 1.1}, dates)["stage"], "alert")        # an alert is never hidden

    def test_rows_without_fingerprint_have_no_level(self):
        z = quiet(50, seed=2)
        z.iloc[:10] = np.nan
        result = self.monitor.run(z)
        self.assertTrue(result["level"].iloc[:10].isna().all())
        self.assertEqual(stage(result["level"].iloc[0]), "insufficient_history")
        self.assertIsNone(describe(result.iloc[0], pd.date_range("2026-01-01", periods=50))["level"])


if __name__ == "__main__":
    unittest.main()
