"""Cross-source agreement between news sentiment and the market move."""
import unittest

from ml.correlation.agreement import assess_agreement, classify, weighted_sentiment


def match(score, proximity=1.0, entity=1.0):
    return {"sentiment": None if score is None else {"sentiment_score": score}, "components": {"temporal_proximity": proximity, "asset_match": entity}}


class AgreementTests(unittest.TestCase):
    def test_weighted_sentiment_hand_computed(self):
        # weights 1.0 and 0.5 → (0.8 - 0.4 * 0.5) / 1.5 = 0.4; the unscored article is ignored
        value, count = weighted_sentiment([match(0.8), match(-0.4, proximity=0.5), match(None)])
        self.assertAlmostEqual(value, 0.4)
        self.assertEqual(count, 2)

    def test_states(self):
        self.assertEqual(classify(0.5, 0.04, 3.0), "supports")
        self.assertEqual(classify(-0.5, -0.04, -3.0), "supports")
        self.assertEqual(classify(0.5, -0.04, -3.0), "contradicts")
        self.assertEqual(classify(0.05, -0.04, -3.0), "neutral_news")
        self.assertEqual(classify(0.5, 0.001, 0.2), "small_move")
        self.assertEqual(classify(0.5, float("nan"), 3.0), "unavailable")
        self.assertEqual(classify(None, 0.04, 3.0), "unavailable")

    def test_assessment_from_a_correlation_result(self):
        found = {"status": "aligned_news_found", "matches": [match(0.7)]}
        result = assess_agreement(found, "crypto", -0.08, -4.0)
        self.assertEqual(result["state"], "contradicts")
        self.assertIn("-8.00%", result["explanation"])
        self.assertIn("does not show", result["interpretation"])
        self.assertEqual(assess_agreement({"status": "no_aligned_news", "matches": []}, "crypto", -0.08, -4.0)["state"], "market_only")
        self.assertEqual(assess_agreement({"status": "news_unavailable", "matches": []}, "crypto", -0.08, -4.0)["state"], "unavailable")

    def test_opposed_articles_are_not_reported_as_neutral(self):
        opposed = {"status": "aligned_news_found", "matches": [match(-0.96), match(0.79)]}
        self.assertEqual(assess_agreement(opposed, "crypto", -0.068, -5.0)["state"], "mixed_news")
        weak = {"status": "aligned_news_found", "matches": [match(-0.05), match(0.08)]}
        self.assertEqual(assess_agreement(weak, "crypto", -0.068, -5.0)["state"], "neutral_news")

    def test_currency_pairs_have_no_defined_direction(self):
        self.assertEqual(assess_agreement({"status": "aligned_news_found", "matches": [match(0.7)]}, "forex", 0.02, 3.0)["state"], "not_applicable")


if __name__ == "__main__":
    unittest.main()
