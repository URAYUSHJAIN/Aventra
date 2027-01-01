"""NSE data through the real API with the job queue of a local run: served from memory, never written to the database. Prices are invented."""
import threading
import time
from unittest.mock import patch

from sqlalchemy import func, select

from backend.app import create_app
from ml.data import db
from ml.jobs import queue
from ml.tests.test_nse_mcp import FakeNse, NseTestCase

IID = "XNSE:INVENTED"


class NseApiTests(NseTestCase):
    environment = {**NseTestCase.environment, "AVENTRA_JOB_MODE": "inline"}

    def test_analysis_runs_in_the_background_and_is_served_from_memory(self):
        fake = FakeNse(bonus_at=500)
        with patch("requests.request", side_effect=fake):
            client = create_app({"TESTING": True}).test_client()
            first = client.get(f"/api/intelligence/{IID}")
            self.assertEqual(first.status_code, 202)
            pause, deadline = threading.Event(), time.monotonic() + 60      # time.sleep is patched in this test case
            while (answer := client.get(f"/api/intelligence/{IID}")).status_code == 202 and time.monotonic() < deadline:
                pause.wait(0.1)
            self.assertEqual(answer.status_code, 200, answer.get_json())
            data = answer.get_json()["data"]
            self.assertEqual(data["data_source"]["market"]["provider"], "nse_mcp")
            self.assertEqual([a["treatment"] for a in data["data_source"]["market"]["corporate_actions"]["items"]], ["adjusted"])
            self.assertEqual(data["models"]["isolation_forest"]["status"], "not_permitted")
            for event in data["events"]:
                self.assertEqual(client.get(f"/api/evidence/{event['event_id']}").status_code, 200)
            self.assertEqual(client.get(f"/api/market/{IID}").get_json()["data"]["data_source"]["provider"], "nse_mcp")
            job_id = first.get_json()["data"]["job"]["id"]      # the result is served a moment before the job itself is marked as done
            while (job := queue.get(job_id))["status"] != "done" and time.monotonic() < deadline:
                pause.wait(0.1)
            self.assertEqual((job["status"], set(job["result"])), ("done", {"run_id"}))      # no score in the job summary either
        with db.get_engine().connect() as conn:
            for table in (db.prices, db.analysis_runs, db.events, db.alerts):
                self.assertEqual(conn.execute(select(func.count()).select_from(table)).scalar(), 0, table.name)

    def test_switched_off_nothing_is_requested_from_nse(self):
        with patch.dict("os.environ", {"AVENTRA_NSE_MCP": ""}), patch("requests.request") as call:
            answer = create_app({"TESTING": True}).test_client().get(f"/api/market/{IID}")
        self.assertEqual((answer.status_code, answer.get_json()["code"]), (422, "NO_PROVIDER_FOR_ASSET"))      # the invented stock is in no other provider's listing
        call.assert_not_called()
