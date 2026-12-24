"""EXP-06 news timing: time zone of the archive, publisher panel, robust surprise and the shifted reference."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

from ml.evaluation import news_branch as nb


class HeadlineTests(unittest.TestCase):
    def load(self, rows):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "h.csv"
            pd.DataFrame(rows, columns=["published_on", "title", "source"]).to_csv(path, index=False)
            with patch.object(nb, "HEADLINES", path):
                return nb.load_headlines()

    def steady(self, source="steady"):
        return [(f"{q.start_time:%Y-%m-%d} 12:00:00", f"Market note {i}", source) for i, q in enumerate(pd.period_range("2020-01-01", "2024-12-31", freq="Q"))]

    def test_local_time_is_converted_to_the_utc_day(self):
        news, _ = self.load(self.steady() + [("2024-01-11 00:14:04", "SEC announces Bitcoin ETFs are approved", "steady")])
        self.assertEqual(news["date"].tolist(), ["2024-01-10"])          # 20:44 UTC on the day before

    def test_publishers_that_join_later_are_left_out(self):
        news, info = self.load(self.steady() + [("2021-05-05 12:00:00", "Bitcoin falls", "steady"), ("2024-05-05 12:00:00", "Bitcoin rises", "newcomer")])
        self.assertEqual(info["panel_publishers"], ["steady"])
        self.assertEqual(news["title"].tolist(), ["Bitcoin falls"])

    def test_linking_separates_the_two_assets_and_excludes_namesakes(self):
        news, _ = self.load(self.steady() + [("2022-03-01 12:00:00", "Bitcoin and Ether slide &amp; recover", "steady"), ("2022-03-02 12:00:00", "Bitcoin Cash and Ethereum Classic rally", "steady")])
        self.assertEqual(sorted(news["instrument_id"]), ["CRYPTO:CB-BTC-USD", "CRYPTO:CB-ETH-USD"])
        self.assertIn("slide & recover", news["title"].iloc[0])


class TimingTests(unittest.TestCase):
    def market(self, n=600, seed=0):
        rng = np.random.default_rng(seed)
        dates = pd.date_range("2020-01-01", periods=n).strftime("%Y-%m-%d")
        return pd.DataFrame({"return": rng.normal(0, 0.03, n), "score": 0.0, "unusual": rng.random(n) < 0.05}, index=pd.Index(dates, name="date"))

    def news(self, market, linked, seed=1):
        rng, rows = np.random.default_rng(seed), []
        for date, day in market.iterrows():
            for k in range(rng.poisson(40 if linked and day["unusual"] else 10)):
                rows.append((f"{date}-{k}", date))
        return pd.DataFrame(rows, columns=["title", "date"])

    def test_related_series_are_found(self):
        market = self.market()
        result = nb.asset_result(market, self.news(market, linked=True))
        self.assertGreater(result["surprise_gap"], 3)
        self.assertLess(result["surprise_p"], 0.01)

    def test_unrelated_series_give_no_effect(self):
        p = [nb.asset_result(m := self.market(seed=s), self.news(m, linked=False, seed=s + 50))["surprise_p"] for s in range(6)]
        self.assertGreater(float(np.median(p)), 0.05)

    def test_shift_covers_every_lag_from_the_minimum_in_both_directions(self):
        values = np.arange(100.0)
        first = nb.shifted_statistic(values, lambda x: float(x[0]))
        self.assertEqual(len(first), 100 - 2 * nb.MIN_SHIFT + 1)
        self.assertEqual(set(first), set(np.arange(30.0, 71.0)))


if __name__ == "__main__":
    unittest.main()
