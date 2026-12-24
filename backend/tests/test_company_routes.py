"""Company API: search, one family, company of a share, typed errors and the stale copy. GLEIF is replaced by shortened real answers."""
import unittest
from unittest.mock import patch

import requests

from backend.app import create_app
from ml import config
from ml.data import store
from ml.tests.test_companies import APPLE, RELIANCE, SAAVN, CompanyTestCase, fake_gleif, share


def offline(*_, **__):
    raise requests.ConnectionError("offline")


class CompanyRouteTests(CompanyTestCase):
    def setUp(self):
        super().setUp()
        self.client = create_app({"TESTING": True}).test_client()
        store.upsert_instruments([share("XNSE:RELIANCE", "RELIANCE INDUSTRIES LTD", isin="INE002A01018"), share("XNAS:AAPL", "Apple Inc.", "US", isin="US0378331005"),
                                  share("XNSE:BEES", "Nifty Bees", asset_class="etf"), share("XNSE:OTHER", "Other Company Ltd")])

    def get(self, path, source=fake_gleif):
        with patch("requests.request", side_effect=source) as call:
            answer = self.client.get(f"/api/companies/{path}")
        self.calls = call.call_count
        return answer.status_code, answer.get_json()

    def test_search_puts_the_exact_name_first_and_keeps_similar_names(self):
        status, body = self.get("search?q=reliance industries ltd")
        items = body["data"]["items"]
        self.assertEqual((status, items[0]["lei"], items[0]["exact"], items[0]["instrument_id"], items[0]["matched_by"]), (200, RELIANCE, True, "XNSE:RELIANCE", "name"))
        self.assertEqual((len(items), [i["exact"] for i in items[1:]]), (5, [False] * 4))
        self.assertEqual(self.get("search?q=no such name")[1]["data"]["items"], [])

    def test_search_by_lei_and_isin(self):
        self.assertEqual(self.get(f"search?q={RELIANCE.lower()}")[1]["data"]["searched_by"], "lei")
        body = self.get("search?q=US0378331005")[1]["data"]
        self.assertEqual((body["searched_by"], body["items"][0]["instrument_id"], body["items"][0]["matched_by"]), ("isin", "XNAS:AAPL", "isin"))

    def test_search_validates_the_query(self):
        for query in ("", "?q=", "?q=a", "?q=" + "a" * 101, "?q=abc%00"):
            self.assertEqual(self.get(f"search{query}")[0], 400)
        self.assertEqual(self.calls, 0)

    def test_family(self):
        status, body = self.get(RELIANCE.lower())
        data = body["data"]
        self.assertEqual((status, data["company"]["instrument_id"]), (200, "XNSE:RELIANCE"))
        self.assertEqual(data["counts"], {"direct_children": 85, "direct_children_returned": 4, "ultimate_children": 114, "by_country": {"IN": 2, "AE": 1, "GB": 1}})
        self.assertTrue(data["truncated"])
        self.assertEqual(data["financials"], {"status": "unavailable", "reason": "not_in_source"})
        self.assertEqual((data["source"]["licence"], data["source"]["data_date"], data["source"]["stale"]), ("CC0 1.0", "2026-12-24T08:00:00Z", False))
        self.assertTrue(data["source"]["limits"])
        self.get(RELIANCE)
        self.assertEqual(self.calls, 0)          # second visit comes from the database

    def test_family_of_a_subsidiary_links_the_parent(self):
        data = self.get(SAAVN)[1]["data"]
        self.assertEqual((data["parents"]["direct"]["company"]["instrument_id"], data["company"]["instrument_id"], data["children"]), ("XNSE:RELIANCE", None, []))

    def test_errors(self):
        self.assertEqual((lambda s, b: (s, b["code"]))(*self.get(RELIANCE[:-1] + "2")), (400, "INVALID_LEI"))
        self.assertEqual((lambda s, b: (s, b["code"]))(*self.get(APPLE)), (404, "COMPANY_NOT_FOUND"))
        status, body = self.get(RELIANCE, offline)
        self.assertEqual((status, body["success"], body["code"]), (503, False, "PROVIDER_UNAVAILABLE"))
        self.assertNotIn("offline", body["error"])

    def test_stale_copy_when_gleif_is_down(self):
        self.get(RELIANCE)
        self.age(f"family:{RELIANCE}", config.COMPANY_CACHE_DAYS + 1)
        status, body = self.get(RELIANCE, offline)
        self.assertEqual((status, body["data"]["source"]["stale"], body["data"]["source"]["stale_reason"]), (200, True, "PROVIDER_UNAVAILABLE"))

    def test_company_of_a_share(self):
        apple, reliance = self.get("by-instrument/XNAS:AAPL")[1]["data"], self.get("by-instrument/XNSE:RELIANCE")[1]["data"]
        self.assertEqual((apple["lei"], apple["matched_by"]), (APPLE, "isin"))
        self.assertEqual((reliance["lei"], reliance["matched_by"]), (RELIANCE, "name"))      # GLEIF does not know this ISIN
        for iid, code in (("XNSE:OTHER", "COMPANY_NOT_FOUND"), ("XNSE:BEES", "COMPANY_NOT_FOUND"), ("XNSE:NONE", "INSTRUMENT_NOT_FOUND")):
            status, body = self.get(f"by-instrument/{iid}")
            self.assertEqual((status, body["code"]), (404, code))
        self.assertEqual(self.get("by-instrument/BAD:ID")[0], 400)


if __name__ == "__main__":
    unittest.main()
