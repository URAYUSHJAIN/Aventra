"""The headline sentence of an explanation must agree with whether the detector flagged the day."""
import unittest

from ml.evidence.chain import build_explanation


def what(features, flagged, stage=None):
    assessment = {"trading_date": "2026-12-22", "fingerprint_score": 0.4,
                  "anomaly": {"anomaly_score": 0.3, "severity": "LOW", "is_anomaly": flagged,
                              "contributing_features": [{"feature": f, "label": f, "explanation": f} for f in features]},
                  "correlation": {"status": "news_unavailable", "window": {"session_open": "a", "session_close": "b"}},
                  "risk": {"score": 1.0, "level": "LOW", "components": []}, "escalation": {"stage": stage, "explanation": ""} if stage else None}
    return build_explanation(assessment, "Bitcoin")["what"]


class WhatSentenceTests(unittest.TestCase):
    def test_flagged_day_is_unchanged(self):
        self.assertEqual(what(["range_pct"], True), "Bitcoin showed behaviour that deviated from its own historical baseline on 2026-12-22.")

    def test_unflagged_day_says_moved_only_for_a_return(self):
        self.assertEqual(what(["range_pct", "return_1"], False), "Bitcoin moved more than usual on 2026-12-22, but its anomaly score stayed below the fixed limit of 0.65.")
        self.assertEqual(what(["log_volume"], False), "Bitcoin's trading volume was unusual on 2026-12-22, but its anomaly score stayed below the fixed limit of 0.65.")

    def test_build_up_or_adaptive_alert_is_not_denied(self):
        self.assertEqual(what(["return_1"], False, "alert"), "Bitcoin moved more than usual on 2026-12-22, but its anomaly score stayed below the fixed limit of 0.65.")

    def test_no_features(self):
        self.assertEqual(what([], False), "No behavioural dimension of Bitcoin deviated beyond 2 robust standard deviations on 2026-12-22.")


if __name__ == "__main__":
    unittest.main()
