"""Event replay endpoints on the committed file (offline)."""
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.tests import test_api_routes as api
from ml import config


class ReplayRouteTests(api.ApiTestCase):
    def test_list_has_the_summary_but_no_days(self):
        data = self.client.get("/api/event-replays").get_json()["data"]
        self.assertEqual(len(data["events"]), data["summary"]["events"])
        self.assertTrue(all("days" not in e and e["source"].startswith("https://") for e in data["events"]))
        self.assertEqual(data["fixed_limit"], config.ANOMALY_THRESHOLD)

    def test_one_event(self):
        data = self.client.get("/api/event-replays/A01").get_json()["data"]
        self.assertEqual((data["instrument_id"], data["date"]), ("FX:USDCHF", "2015-01-15"))
        self.assertEqual([d["offset"] for d in data["days"]], list(range(-30, 2)))

    def test_unknown_event_and_missing_file(self):
        missing = self.client.get("/api/event-replays/X99")
        self.assertEqual((missing.status_code, missing.get_json()["code"]), (404, "NOT_FOUND"))
        with patch.object(config, "REFERENCE_DIR", Path(self.tmp.name) / "none"):
            response = self.client.get("/api/event-replays")
        self.assertEqual((response.status_code, response.get_json()["code"]), (503, "REPLAYS_UNAVAILABLE"))


if __name__ == "__main__":
    unittest.main()
