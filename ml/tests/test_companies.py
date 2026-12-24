"""Company register (GLEIF): parsing of shortened real answers, LEI check digits, cache with stale copy, safe instrument links. No network."""
import json
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

import requests
from sqlalchemy import update

from ml import config
from ml.companies import cache, gleif, matching
from ml.data import db, migrate, store
from ml.instruments import master
from ml.providers import http
from ml.providers.base import ProviderUnavailable

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "gleif_reliance.json").read_text(encoding="utf-8"))
RELIANCE, SAAVN, DUBAI, APPLE = "5493003UOETFYRONLG31", "9845003D2F3A1086DA06", "98450001H86WFAE59894", "HWUPKR0MPOU8FGXBT394"


def response(body=None, status=200):
    r = requests.Response()
    r.status_code = status
    r._content = json.dumps(body if body is not None else {"errors": [{"status": str(status)}]}).encode()
    return r


def fake_gleif(method, url, params=None, headers=None, **_):
    """Answers like api.gleif.org for Reliance and its subsidiary Saavn; 404 for everything else."""
    path, params = url.removeprefix(config.GLEIF_BASE_URL), params or {}
    if path == "/lei-records":
        if "filter[isin]" in params:
            return response(FIXTURE["apple_isin" if params["filter[isin]"] == "US0378331005" else "empty"])
        return response(FIXTURE["search" if "reliance" in params["filter[entity.legalName]"].lower() else "empty"])
    known = {
        f"/lei-records/{RELIANCE}": "record", f"/lei-records/{RELIANCE}/direct-children": "children", f"/lei-records/{RELIANCE}/direct-child-relationships": "relations",
        f"/lei-records/{RELIANCE}/ultimate-children": "ultimate", f"/lei-records/{RELIANCE}/isins": "isins",
        f"/lei-records/{RELIANCE}/direct-parent-reporting-exception": "exception", f"/lei-records/{RELIANCE}/ultimate-parent-reporting-exception": "exception",
        f"/lei-records/{SAAVN}": "child_record", f"/lei-records/{SAAVN}/direct-parent": "record", f"/lei-records/{SAAVN}/ultimate-parent": "record",
        f"/lei-records/{SAAVN}/direct-parent-relationship": "child_relation", f"/lei-records/{SAAVN}/ultimate-parent-relationship": "child_relation",
        f"/lei-records/{SAAVN}/direct-children": "empty", f"/lei-records/{SAAVN}/direct-child-relationships": "empty",
        f"/lei-records/{SAAVN}/ultimate-children": "empty", f"/lei-records/{SAAVN}/isins": "empty",
    }
    return response(FIXTURE[known[path]]) if path in known else response(status=404)


def share(iid, name, country="IN", isin=None, asset_class="equity"):
    exchange, symbol = iid.split(":")
    return master.instrument_row(iid, symbol, name, asset_class, exchange, country=country, isin=isin, source="t", class_source="t", class_confidence=1)


class CompanyTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        http.reset_state()
        self.patches = [patch.object(config, "DB_PATH", Path(self.tmp.name) / "c.sqlite3"), patch("time.sleep")]
        for p in self.patches:
            p.start()
        migrate.upgrade()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        db.dispose_engines()
        self.tmp.cleanup()

    def age(self, key, days):
        with store.begin() as conn:
            conn.execute(update(db.company_cache).where(db.company_cache.c.cache_key == key).values(fetched_at=store.now_utc() - timedelta(days=days)))


class LeiTests(unittest.TestCase):
    def test_check_digits(self):
        for lei in (RELIANCE, SAAVN, DUBAI, APPLE):
            self.assertTrue(gleif.is_valid_lei(lei), lei)
        for bad in ("", RELIANCE[:-1], RELIANCE[:-1] + "2", RELIANCE.lower(), "5493003UOETFYRONGL31", RELIANCE + "1", "5493003UOETFYRONLG3A", RELIANCE + "\n"):
            self.assertFalse(gleif.is_valid_lei(bad), bad)


class ParsingTests(CompanyTestCase):
    def test_family_with_relations_and_reporting_exception(self):
        with patch("requests.request", side_effect=fake_gleif) as call:
            family = gleif.family(RELIANCE)
        self.assertEqual(family["company"]["legal_name"], "RELIANCE INDUSTRIES LIMITED")
        self.assertEqual((family["company"]["country"], family["company"]["city"], family["company"]["status"]), ("IN", "MUMBAI", "ACTIVE"))
        self.assertEqual((family["direct_children_total"], family["ultimate_children_total"], len(family["children"])), (85, 114, 4))
        self.assertEqual(family["parents"]["direct"], {"status": "exception", "reason": "NON_CONSOLIDATING", "company": None, "relation": None})
        self.assertEqual(family["data_date"], "2026-12-24T08:00:00Z")
        saavn = next(c for c in family["children"] if c["lei"] == SAAVN)
        self.assertEqual((saavn["relation"]["type"], saavn["relation"]["corroboration"], saavn["relation"]["period_end"]), ("IS_DIRECTLY_CONSOLIDATED_BY", "ENTITY_SUPPLIED_ONLY", "2025-03-31"))
        self.assertTrue(all(c.kwargs["headers"]["User-Agent"] == config.GLEIF_USER_AGENT for c in call.call_args_list))

    def test_period_dates_sent_as_local_midnight(self):
        self.assertEqual([gleif._day(d) for d in ("2024-03-31T18:30:00Z", "2024-04-01T00:00:00Z", "2024-04-01T05:00:00Z", None)], ["2024-04-01"] * 3 + [None])
        self.assertEqual(gleif._day("2025-12-31T23:59:59Z"), "2025-12-31")

    def test_isin_check_digit(self):
        self.assertEqual([gleif.is_valid_isin(t) for t in ("US0378331005", "INE002A01018", "US0378331006", "BERKSHIRE123", "")], [True, True, False, False, False])

    def test_long_keys_fit_the_column(self):
        key = "search:" + "ss" * 100
        cache.write(key, {"a": 1})
        self.assertEqual(cache.read(key)[0], {"a": 1})
        self.assertLessEqual(len(cache._column(key)), 200)
        self.assertNotEqual(cache._column(key), cache._column(key + "s"))

    def test_name_in_another_script_keeps_the_legal_name(self):
        with patch("requests.request", side_effect=fake_gleif):
            dubai = next(c for c in gleif.family(RELIANCE)["children"] if c["lei"] == DUBAI)
        self.assertTrue(dubai["legal_name"].startswith("ريلاينس"))
        self.assertEqual(dubai["readable_name"], {"name": "RELIANCE INDUSTRIES (MIDDLE EAST) DMCC", "kind": "other_language"})

    def test_known_parent_and_no_children(self):
        with patch("requests.request", side_effect=fake_gleif):
            family = gleif.family(SAAVN)
        self.assertEqual((family["parents"]["direct"]["status"], family["parents"]["direct"]["company"]["lei"]), ("known", RELIANCE))
        self.assertEqual((family["children"], family["direct_children_total"]), ([], 0))

    def test_children_are_limited_but_the_total_is_kept(self):
        with patch("requests.request", side_effect=fake_gleif), patch.object(config, "COMPANY_MAX_CHILDREN", 2):
            family = gleif.family(RELIANCE)
        self.assertEqual((len(family["children"]), family["direct_children_total"]), (2, 85))

    def test_one_failing_part_fails_the_whole_family(self):
        def broken(method, url, **kwargs):
            return response(status=500) if url.endswith("/direct-child-relationships") else fake_gleif(method, url, **kwargs)
        with patch("requests.request", side_effect=broken), self.assertRaises(ProviderUnavailable):
            gleif.family(RELIANCE)

    def test_unknown_lei(self):
        with patch("requests.request", side_effect=fake_gleif):
            self.assertIsNone(gleif.family(APPLE))


class CacheTests(CompanyTestCase):
    def test_fresh_copy_is_served_without_a_request_and_an_old_one_is_replaced(self):
        first = cache.cached("k", lambda: {"v": 1})
        self.assertEqual((first["payload"], first["stale"]), ({"v": 1}, False))
        self.assertEqual(cache.cached("k", lambda: self.fail("must not load"))["payload"], {"v": 1})
        self.age("k", config.COMPANY_CACHE_DAYS + 1)
        self.assertEqual(cache.cached("k", lambda: {"v": 2})["payload"], {"v": 2})

    def test_stale_copy_only_when_the_source_is_down(self):
        def down():
            raise ProviderUnavailable("down", "gleif")
        with self.assertRaises(ProviderUnavailable):
            cache.cached("k", down)
        cache.write("k", {"v": 1})
        self.age("k", config.COMPANY_CACHE_DAYS + 1)
        answer = cache.cached("k", down)
        self.assertEqual((answer["payload"], answer["stale"], answer["stale_reason"]), ({"v": 1}, True, "PROVIDER_UNAVAILABLE"))

    def test_unknown_things_are_not_stored_and_old_rows_are_removed(self):
        self.assertIsNone(cache.cached("k", lambda: None))
        self.assertIsNone(cache.read("k"))
        cache.write("old", {})
        self.age("old", config.COMPANY_CACHE_KEEP_DAYS + 1)
        cache.write("new", {})
        self.assertIsNone(cache.read("old"))


class MatchingTests(CompanyTestCase):
    def company(self, name, country="IN", lei="L", status="ACTIVE"):
        return {"lei": lei, "legal_name": name, "country": country, "status": status}

    def test_name_key(self):
        self.assertEqual(matching.name_key("Reliance Industries Ltd."), matching.name_key("RELIANCE INDUSTRIES LIMITED"))
        self.assertEqual(matching.name_key("Smith & Co"), matching.name_key("SMITH AND COMPANY"))
        self.assertNotEqual(matching.name_key("Jio Limited"), matching.name_key("Jio Private Limited"))
        self.assertEqual(matching.name_key("ريلاينس ABC"), "")
        self.assertEqual(matching.core_name("Apple Inc."), "apple")

    def test_name_links_need_the_same_name_and_country(self):
        store.upsert_instruments([share("XNSE:RELIANCE", "RELIANCE INDUSTRIES LTD", isin="INE002A01018"), share("XBOM:500325", "RELIANCE INDUSTRIES LTD", isin="INE002A01018"),
                                  share("XNSE:RELETF", "RELIANCE POWER LIMITED", asset_class="etf")])
        links = matching.link([self.company("RELIANCE INDUSTRIES LIMITED", lei="A"), self.company("RELIANCE INDUSTRIES LIMITED", "GB", "B"),
                               self.company("RELIANCE INDUSTRIES HOLDING PRIVATE LIMITED", lei="C"), self.company("RELIANCE POWER LIMITED", lei="D")])
        self.assertEqual(links, {"A": {"instrument_id": "XNSE:RELIANCE", "matched_by": "name"}})

    def test_same_name_with_different_securities_is_not_linked(self):
        store.upsert_instruments([share("XNAS:GOOG", "Alphabet Inc.", "US"), share("XNAS:GOOGL", "Alphabet Inc.", "US")])
        self.assertEqual(matching.link([self.company("Alphabet Inc.", "US")]), {})

    def test_dissolved_companies_and_namesakes_are_not_linked_by_name(self):
        store.upsert_instruments([share("XNSE:ONE", "One Limited")])
        self.assertEqual(matching.link([self.company("ONE LIMITED", status="INACTIVE")]), {})
        self.assertEqual(matching.link([self.company("ONE LIMITED", lei="A"), self.company("One Ltd", lei="B")]), {})
        twice = self.company("ONE LIMITED", lei="A")      # the same company as direct and as ultimate parent
        self.assertEqual(matching.link([twice, dict(twice)])["A"]["instrument_id"], "XNSE:ONE")

    def test_isin_comes_before_the_name(self):
        store.upsert_instruments([share("XNSE:NEW", "New Brand Ltd", isin="INE000000001"), share("XNSE:OLD", "Old Brand Ltd", isin="INE000000002")])
        self.assertEqual(matching.link([self.company("OLD BRAND LIMITED")], {"L": ["INE000000001"]}), {"L": {"instrument_id": "XNSE:NEW", "matched_by": "isin"}})


if __name__ == "__main__":
    unittest.main()
