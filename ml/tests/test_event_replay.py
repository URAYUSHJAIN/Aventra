"""data/reference/event_replays.json: agreement with EXP-05, source texts, no prices, and past-only values (offline)."""
import json
import unittest
from unittest.mock import patch

import numpy as np

from ml import config
from ml.evaluation import event_replay as er, known_events as ke, research_data
from ml.tests.helpers import make_bars


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


class StoredReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.file, cls.events = read(er.OUTPUT), read(ke.EVENTS_FILE)["events"]
        cls.recorded = {e["id"]: e for e in read(er.EXP05)["events"]}
        cls.ready = [e for e in cls.file["events"] if e["status"] == "ok"]

    def test_the_event_day_agrees_with_exp05_for_the_same_detector(self):
        self.assertTrue(self.ready)
        for event in self.ready:
            stored = self.recorded[event["id"]]
            self.assertEqual(event["observation"], stored["observation"], event["id"])
            self.assertEqual(er.fixed_outcome(event), {k: stored["detectors"][er.DETECTOR][k] for k in ("hit", "delay", "early")}, event["id"])

    def test_events_and_texts_come_from_the_events_file(self):
        self.assertEqual([{k: e[k] for k in er.EVENT_FIELDS} for e in self.file["events"]], [{k: e[k] for k in er.EVENT_FIELDS} for e in self.events])

    def test_days_hold_scores_only_and_signals_follow_from_the_limits(self):
        for event in self.file["events"]:
            if event["status"] != "ok":
                self.assertTrue(event["reason"])
                self.assertNotIn("days", event)
                continue
            self.assertEqual([d["offset"] for d in event["days"]], list(range(-er.BEFORE, er.AFTER + 1)), event["id"])
            self.assertEqual(event["days"][er.BEFORE]["date"], event["observation"])
            for day in event["days"]:
                self.assertEqual(set(day), {"date", "offset", "score", "adaptive_limit", "escalation", "signals"})      # no price, no return
                reached = {"fixed_threshold": day["score"] - self.file["fixed_limit"], "adaptive_limit": day["score"] - day["adaptive_limit"], "escalation": day["escalation"] - 1}
                for rule, distance in reached.items():
                    if abs(distance) > 1e-4:      # rounding to 4 digits decides nothing
                        self.assertEqual(rule in day["signals"], distance > 0, (event["id"], day))

    def test_summary_is_the_sum_of_the_events(self):
        self.assertEqual(er.summarise(self.file["events"]), self.file["summary"])
        count = sum(any(d["signals"] for d in e["days"] if d["offset"] < 0) for e in self.ready)
        self.assertEqual(self.file["summary"]["rules"]["any"]["events_with_signal_before"], count)
        self.assertEqual((self.file["summary"]["events"], self.file["summary"]["available"]), (len(self.events), len(self.ready)))


class ReplayCalculationTests(unittest.TestCase):
    EVENT = {"id": "T1", "group": "act", "instrument_id": "FX:USDXXX", "date": "2024-12-02", "title": "t", "source": "https://example.org"}

    def bars(self, n=640):
        bars = make_bars(n, start="2022-07-01")
        bars["timestamp"] = bars["timestamp"].dt.normalize()
        bars[["open", "high", "low", "volume"]] = np.nan
        return bars[["timestamp", "open", "high", "low", "close", "volume"]]

    def replay(self, bars, **event):
        with patch.object(research_data, "load_bars", return_value=bars):
            return er.replay_event({**self.EVENT, **event})

    def test_later_observations_do_not_change_a_replay(self):
        bars = self.bars(660)
        full = self.replay(bars)
        self.assertEqual(full["status"], "ok")
        _, at = ke.as_of_rows(bars, self.EVENT["date"])
        changed = bars.copy()
        changed.loc[changed["timestamp"] > full["observation"] + "T23:59Z", "close"] *= 3
        self.assertEqual(self.replay(changed)["days"][:-1], full["days"][:-1])
        self.assertNotEqual(self.replay(changed)["days"][-1]["score"], full["days"][-1]["score"])      # the day after the event did change

    def test_a_jump_on_the_event_day_is_a_signal_on_that_day_only(self):
        bars = self.bars()
        row = int((bars["timestamp"] >= "2024-12-02").to_numpy().argmax())
        bars.loc[bars.index >= row, "close"] *= 1.25
        out = self.replay(bars)
        self.assertIn("fixed_threshold", out["days"][er.BEFORE]["signals"])
        self.assertNotIn("fixed_threshold", [s for d in out["days"][:er.BEFORE] for s in d["signals"]])
        self.assertEqual(er.fixed_outcome(out), {"hit": True, "delay": 0, "early": False})

    def test_missing_or_short_data_makes_the_event_unavailable(self):
        with patch.object(research_data, "load_bars", side_effect=FileNotFoundError):
            self.assertEqual(er.replay_event(self.EVENT)["status"], "unavailable")
        for out in (self.replay(self.bars(100)), self.replay(self.bars(), date="2023-03-01")):
            self.assertEqual(out["status"], "unavailable")
            self.assertIn("too little history", out["reason"])
        self.assertEqual(er.summarise([out])["available"], 0)
        self.assertIsNone(er.summarise([out])["rules"]["any"]["expected_by_chance"])

    def test_a_changed_snapshot_is_an_error_not_an_unavailable_event(self):
        with patch.object(research_data, "load_bars", side_effect=ValueError("hash")), self.assertRaises(ValueError):
            er.replay_event(self.EVENT)


if __name__ == "__main__":
    unittest.main()
