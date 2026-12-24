"""Alert endpoints and the event stream, on the synthetic TEST:DEMO instrument (offline)."""
import json
import unittest
from datetime import timedelta
from unittest.mock import patch

from sqlalchemy import update

from backend.services import alert_service as svc
from backend.tests import test_api_routes as api
from ml.data import db, store
from ml.news.finbert import FinBertUnavailable


def save(alert_id="AL-TEST_DEMO-20260630", current=True, date="2026-06-30"):
    with store.begin() as conn:
        store._save_alerts(conn, "TEST:DEMO", "r", [{"alert_id": alert_id, "instrument_id": "TEST:DEMO", "trading_date": date, "is_current": current}])


def parse(body: str) -> list[dict]:
    blocks = [dict(line.split(": ", 1) for line in b.split("\n") if ": " in line and not line.startswith(":")) for b in body.split("\n\n")]
    return [{**b, "data": json.loads(b["data"])} for b in blocks if "event" in b]


class AlertRestTests(api.ApiTestCase):
    def test_alerts_of_an_analysis(self):
        with patch("ml.news.ingest.get_news_analysis_service", side_effect=FinBertUnavailable("forced")), patch("ml.correlation.correlate.semantic.similarities", return_value=None):
            result = self.client.get("/api/intelligence/TEST:DEMO").get_json()["data"]
        adaptive = result["adaptive"]
        self.assertEqual(adaptive["status"], "ok")
        self.assertEqual(result["current_assessment"]["anomaly"]["score_status"], "scored")
        for item in [result["current_assessment"], *result["events"]]:
            self.assertIn(item["attribution"]["status"], {"ok", "nothing_to_attribute"})
            self.assertEqual(item["risk"]["max_reachable"], 100.0 if item["risk"]["basis"] == "market_and_news" else 55.0)
        data = self.client.get("/api/alerts?instrument=TEST:DEMO&limit=100").get_json()["data"]
        self.assertEqual([a["alert_id"] for a in data["alerts"]], [a["alert_id"] for a in adaptive["alerts"]])
        self.assertTrue(data["latest_event_id"].startswith(data["alerts"][0]["first_seen_at"] + "|AL-"))
        self.assertEqual(self.client.get(f"/api/alerts/{adaptive['alerts'][0]['alert_id']}").get_json()["data"]["narrative"], adaptive["alerts"][0]["narrative"])
        self.assertEqual(len(self.client.get("/api/alerts?limit=2").get_json()["data"]["alerts"]), 2)
        first = adaptive["alerts"][0]
        self.assertIs(first["withdrawn"], False)
        series = [{**day, "triggers": [] if day["date"] == first["trading_date"] else day["triggers"]} for day in adaptive["series"]]
        for run, block, withdrawn in (("RUN-W1", {"status": "failed"}, False), ("RUN-W2", {**adaptive, "series": series, "alerts": adaptive["alerts"][1:]}, True), ("RUN-W3", adaptive, False)):
            store.save_run({**result, "run_id": run, "adaptive": block})
            self.assertIs(self.client.get(f"/api/alerts/{first['alert_id']}").get_json()["data"]["withdrawn"], withdrawn, run)
        with patch.dict("os.environ", {"AVENTRA_ENABLE_SYNTHETIC_TEST_DATA": ""}):
            self.assertEqual(self.client.get("/api/alerts").get_json()["data"], {"alerts": [], "latest_event_id": None})
            self.assertEqual(self.client.get(f"/api/alerts/{adaptive['alerts'][0]['alert_id']}").status_code, 404)

    def test_invalid_input_and_unknown_alert(self):
        self.assertEqual(self.client.get("/api/alerts?instrument=bad!id").status_code, 400)
        self.assertEqual(self.client.get("/api/alerts?limit=x").status_code, 400)
        missing = self.client.get("/api/alerts/AL-NOPE")
        self.assertEqual((missing.status_code, missing.get_json()["code"]), (404, "NOT_FOUND"))


class AlertStreamTests(api.ApiTestCase):
    def setUp(self):
        super().setUp()
        self.assertEqual(svc._open_streams, 0)

    def stream(self, seconds=0.05, headers=None, **changes):
        with patch.multiple(svc, MAX_SECONDS=seconds, POLL_SECONDS=0, **changes):
            response = self.client.get("/api/alerts/stream", headers=headers or {})
            return response, response.get_data(as_text=True)

    def test_hello_and_bye_without_replaying_older_alerts(self):
        save()
        response, body = self.stream()
        self.assertEqual((response.status_code, response.mimetype), (200, "text/event-stream"))
        self.assertEqual((response.headers["Cache-Control"], response.headers["X-Accel-Buffering"]), ("no-cache, no-transform", "no"))
        self.assertRegex(body, r"^retry: 5000\n\nid: \d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ\|\nevent: hello\n")
        self.assertEqual([m["event"] for m in parse(body)], ["hello", "bye"])
        self.assertEqual(svc._open_streams, 0)

    def test_new_current_alert_is_sent_once_and_past_days_are_not(self):
        with patch.multiple(svc, MAX_SECONDS=0.2, POLL_SECONDS=0):
            stream = svc.AlertStream()
            messages = [next(stream)]
            save("AL-OLD", current=False)
            save("AL-NEW")
            messages += list(stream)
            stream.close()
        sent = [m for m in parse("".join(messages)) if m["event"] == "alert"]
        self.assertEqual([m["data"]["alert_id"] for m in sent], ["AL-NEW"])
        self.assertEqual(sent[0]["id"], f"{sent[0]['data']['first_seen_at']}|AL-NEW")

    def test_last_event_id_resumes_after_that_alert(self):
        save("AL-B")
        stamp = store.get_alert("AL-B")["first_seen_at"]
        earlier = store.iso(store.utc(stamp) - timedelta(hours=1))
        for last, expected in ((f"{earlier}|AL-A", ["AL-B"]), (f"{stamp}|AL-A", ["AL-B"]), (f"{stamp}|AL-B", []), ("' OR 1=1", [])):
            _, body = self.stream(headers={"Last-Event-ID": last})
            self.assertEqual([m["data"]["alert_id"] for m in parse(body) if m["event"] == "alert"], expected, last)

    def test_alert_stored_while_reconnecting_is_delivered(self):
        _, body = self.stream()
        hello = parse(body)[0]
        self.assertIn("id", hello)                 # without an id the browser would reconnect without Last-Event-ID
        save("AL-GAP")
        _, body = self.stream(headers={"Last-Event-ID": hello["id"]})
        self.assertEqual([m["data"]["alert_id"] for m in parse(body) if m["event"] == "alert"], ["AL-GAP"])

    def test_late_commit_with_an_earlier_time_is_delivered_after_a_reconnect(self):
        save("AL-B")
        stamp = store.get_alert("AL-B")["first_seen_at"]
        with store.begin() as conn:                # another run stamped its alert 20 s earlier, but committed it later
            store._save_alerts(conn, "TEST:OTHER", "r2", [{"alert_id": "AL-LATE", "instrument_id": "TEST:OTHER", "trading_date": "2026-06-30", "is_current": True}])
            conn.execute(update(db.alerts).where(db.alerts.c.alert_id == "AL-LATE").values(first_seen_at=store.utc(stamp) - timedelta(seconds=20)))
        _, body = self.stream(headers={"Last-Event-ID": f"{stamp}|AL-B"})
        self.assertEqual([m["data"]["alert_id"] for m in parse(body) if m["event"] == "alert"], ["AL-LATE"])

    def test_resume_position_never_moves_back_and_a_clean_end_advances_it(self):
        save("AL-B")
        stamp = store.get_alert("AL-B")["first_seen_at"]
        later = store.iso(store.utc(stamp) + timedelta(seconds=30))
        _, body = self.stream(headers={"Last-Event-ID": f"{later}|AL-C"})
        messages = parse(body)
        self.assertEqual([(m["event"], m["id"]) for m in messages[:2]], [("hello", f"{later}|AL-C"), ("alert", f"{later}|AL-C")])
        self.assertGreaterEqual(messages[-1]["id"], f"{later}|")

    def test_keep_alive(self):
        self.assertIn(": keep-alive\n\n", self.stream(KEEP_ALIVE_SECONDS=0)[1])

    def test_limit_and_release_when_a_client_leaves_before_reading(self):
        held = [svc.AlertStream() for _ in range(svc.MAX_STREAMS)]
        response = self.client.get("/api/alerts/stream")
        self.assertEqual((response.status_code, response.get_json()["code"]), (503, "STREAM_BUSY"))
        for stream in held:
            stream.close()
            stream.close()
        self.assertEqual(svc._open_streams, 0)
        self.assertEqual(self.stream()[0].status_code, 200)


if __name__ == "__main__":
    unittest.main()
