"""Golden test: the adaptive layer is additive. On TEST:DEMO every published score, flag, risk value and escalation level must equal
the values captured on 2026-12-23, before the layer existed (ml/tests/fixtures/golden_demo.json).

Regenerate only when a change to those numbers is intended:  py -3.12 -m ml.tests.test_golden_demo --capture
"""
import json
import sys
import unittest
from pathlib import Path

from ml.tests import test_pipeline_demo as demo      # module import: unittest would collect an imported TestCase twice

FIXTURE = Path(__file__).parent / "fixtures" / "golden_demo.json"


def _assessment(a: dict) -> dict:
    keys = ("anomaly_id", "anomaly_score", "severity", "is_anomaly", "scores", "model_agreement")
    return {"trading_date": a["trading_date"], "anomaly": {k: a["anomaly"][k] for k in keys}, "fingerprint_score": a["fingerprint_score"],
            "risk": {k: a["risk"][k] for k in ("score", "level", "basis", "components")}, "escalation": a["escalation"],
            "correlation": {k: a["correlation"][k] for k in ("status", "best_score")}, "evidence_types": [e["type"] for e in a["evidence"]]}


def view(result: dict) -> dict:
    return {"threshold": result["anomaly"]["threshold"], "flagged_count": result["anomaly"]["flagged_count"], "window": result["anomaly"]["window"],
            "series": [[r["date"], r["anomaly_score"], r["is_anomaly"], r["severity"]] for r in result["market"]["series"]],
            "current": _assessment(result["current_assessment"]), "events": [_assessment(e) for e in result["events"]],
            "escalation": result["escalation"], "news_count": len(result["news"]["items"])}


class GoldenDemoTest(unittest.TestCase):
    setUp, tearDown = demo.DemoPipelineTests.setUp, demo.DemoPipelineTests.tearDown

    def run_demo(self) -> dict:
        from ml.pipelines.intelligence import run_intelligence
        return json.loads(json.dumps(view(run_intelligence("TEST:DEMO", persist=False))))

    def assertSame(self, actual, expected, path="result"):
        if isinstance(expected, dict):
            self.assertEqual(set(actual), set(expected), path)
            for key in expected:
                self.assertSame(actual[key], expected[key], f"{path}.{key}")
        elif isinstance(expected, list):
            self.assertEqual(len(actual), len(expected), path)
            for i, item in enumerate(expected):
                self.assertSame(actual[i], item, f"{path}[{i}]")
        elif isinstance(expected, float) and isinstance(actual, (int, float)):
            self.assertAlmostEqual(actual, expected, places=9, msg=path)
        else:
            self.assertEqual(actual, expected, path)

    def test_existing_values_are_unchanged(self):
        self.assertSame(self.run_demo(), json.loads(FIXTURE.read_text(encoding="utf-8")))


if __name__ == "__main__" and "--capture" in sys.argv:
    case = GoldenDemoTest("test_existing_values_are_unchanged")
    case.setUp()
    try:
        FIXTURE.write_text(json.dumps(case.run_demo(), indent=1), encoding="utf-8")
    finally:
        case.tearDown()
elif __name__ == "__main__":
    unittest.main()
