"""EXP-08 harness on synthetic series: event rows equal a full recomputation, limits equal the production function, settings follow the protocol."""
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from ml import config
from ml.adaptive.deviation import deviation_paths
from ml.adaptive.limits import LimitSettings, adaptive_limits
from ml.adaptive.regime import regime_frame
from ml.adaptive.vector import build_vector
from ml.anomaly.ensemble import combine
from ml.anomaly.statistical import statistical_scores
from ml.evaluation import adaptive_limit as al, controlled as c4
from ml.features.engineering import compute_features
from ml.fingerprint.baseline import compute_fingerprint
from ml.tests.test_controlled_evaluation import crypto_bars

FAST_VAE = {**config.VAE_PARAMS, "epochs": 2}


class EventRowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bars, cls.bench = crypto_bars(), crypto_bars(seed=8)
        with patch.object(config, "VAE_PARAMS", FAST_VAE):
            cls.scorer = al.Scorer("TEST:X", "crypto", cls.bars, cls.bench, 490, 595, 595, (0.02,))

    def full_recomputation(self, kind, t):
        """Every signal of the changed series, computed from scratch with the production functions."""
        s = self.scorer
        changed = c4.apply_pattern(self.bars, t, kind, s.ctx.sigma)
        feats = compute_features(changed, self.bench, s.ctx.profile)
        fp, meta = compute_fingerprint(feats, s.ctx.feature_set["fingerprint"])
        score = combine(pd.DataFrame({"statistical": statistical_scores(feats, s.ctx.feature_set["statistical"])["statistical_score"], "fingerprint": fp["fingerprint_score"],
                                      "isolation_forest": s.ctx.detectors["isolation_forest"].score(feats)}))["anomaly_score"].to_numpy()
        vectors, vector_meta = build_vector(feats, fp, meta["dimensions"], 595)
        u, complete = vectors.to_numpy(dtype=float), vector_meta["complete"]
        distance, cosine = deviation_paths(u, complete, 595 - config.ADAPTIVE_WINDOW)
        vae = np.full(len(u), np.nan)
        vae[complete] = s.vae.errors(u[complete])
        return {"score": score, "mahalanobis": distance, "cosine": cosine, "vae": vae}, regime_frame(feats)

    def test_event_rows_and_limits_equal_the_production_functions(self):
        for kind, t in (("price_jump_down", 600), ("volume_spike", 640), ("volatility_regime", 650), ("run_up_reversal", 690)):
            fast = self.scorer.event(kind, t)
            values, regime = self.full_recomputation(kind, t)
            np.testing.assert_allclose(fast["rank"], regime["volatility_rank"].iloc[t:], atol=1e-9, err_msg=kind)
            np.testing.assert_allclose(fast["position"], regime["position"].iloc[t:], atol=1e-9, err_msg=kind)
            for name, expected in values.items():
                np.testing.assert_allclose(fast[name], expected[t:], rtol=1e-6, atol=1e-8, err_msg=f"{kind} {name}")
                floor = 0.35 if name == "score" else 0.0
                limit = adaptive_limits(expected, regime["position"], LimitSettings(alpha=0.02, gain=0.15, floor=floor, cap=al.CAPS[name]), first=t)["limit"].to_numpy()[t:]
                np.testing.assert_allclose(al.limit_of(fast, name, 0.02, 0.15, floor), limit, rtol=1e-6, atol=1e-8, err_msg=f"{kind} {name}")

    def test_the_inserted_day_does_not_move_its_own_limit(self):
        clean, event = self.scorer.clean(), self.scorer.event("price_jump_up", 640)
        for name in ("score", *al.METRICS):
            self.assertAlmostEqual(event[f"q_{name}_0.02"].iloc[0], clean[f"q_{name}_0.02"].iloc[640 - 595], places=9)
        self.assertEqual(event["rank"].iloc[0], clean["rank"].iloc[640 - 595])


class RuleTests(unittest.TestCase):
    def rows(self, **columns):
        n = len(columns["score"])
        base = {"rank": [0.5] * n, "position": [0.0] * n, "q_score_0.02": [0.4] * n}
        for m in al.METRICS:
            base |= {m: [0.0] * n, f"q_{m}_0.02": [0.5] * n}
        return pd.DataFrame({**base, **columns})

    def test_alarm_rules(self):
        rows = self.rows(score=[0.66, 0.45, 0.45, np.nan], position=[0.0, 0.0, 1.0, 0.0], mahalanobis=[0.6, 0.6, 0.0, 0.6], vae=[0.6, 0.0, 0.0, np.nan])
        flags, graded = al.rules(rows, {"alpha": 0.02, "gain": 0.15, "floor": 0.35})
        self.assertEqual(flags["fixed_065"].tolist(), [True, False, False, False])
        self.assertEqual(flags["adaptive_limit"].tolist(), [True, True, False, False])       # turbulent day: 0.4 * 1.15 = 0.46
        self.assertEqual(flags["adaptive_no_regime"].tolist(), [True, True, True, False])
        self.assertEqual(flags["consensus_2of3"].tolist(), [True, False, False, False])
        self.assertNotIn("adaptive_with_regime", flags)
        self.assertEqual(graded["adaptive_limit"][3], -1.0)
        self.assertIn("adaptive_with_regime", al.rules(rows, {"alpha": 0.02, "gain": 0.0, "floor": 0.35})[0])

    def item(self, asset_class, clean, events):
        """Scores against a base quantile of 0.4 for alpha 0.01, 0.3 for 0.02 and 0.1 for 0.03."""
        q = {f"q_score_{a}": v for a, v in zip(al.ALPHAS, (0.4, 0.3, 0.1))}
        frame = lambda s: pd.DataFrame({"score": s, "position": 0.0, **q})   # noqa: E731
        return {"asset_class": asset_class, "clean": frame(clean), "events": frame(events).assign(event=range(len(events)), kind="price_jump_up", family="single_day", onset=0, offset=0)}

    def test_settings_maximise_recall_within_the_false_alarm_limit(self):
        quiet = np.r_[np.zeros(99), 0.25]
        scored = [self.item(cls, quiet, [0.22, 0.32, 0.38, 0.5]) for cls in ("crypto", "forex", "mutual_fund")]
        chosen = al.choose_settings(scored)                                  # alpha 0.03 finds all four at 1 % false alarms
        self.assertEqual((chosen["settings"]["alpha"], chosen["settings"]["gain"], chosen["settings"]["floor"]), (0.03, 0.0, 0.20))
        scored[1] = self.item("forex", np.r_[np.zeros(95), [0.25] * 5], [0.22, 0.32, 0.38, 0.5])     # one class over 2 % is enough to rule it out
        chosen = al.choose_settings(scored)
        self.assertEqual((chosen["settings"]["alpha"], chosen["settings"]["floor"], chosen["constraint_met"]), (0.02, 0.20, True))

    def test_test_stage_needs_frozen_settings(self):
        with patch.object(al, "FROZEN_SETTINGS", al.FROZEN_SETTINGS.with_name("does_not_exist.json")), self.assertRaises(SystemExit):
            al.main(["test"])


if __name__ == "__main__":
    unittest.main()
