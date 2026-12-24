"""GDELT news (ml/news/gdelt.py, ml.news.ingest.gdelt_context): one download for all instruments, hard limits, honest coverage,
strict name matching, and no leak into the news of an analysis. Offline: recorded rows, HTTP replaced."""
import gzip
import json
import os
import re
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import requests

from ml import config
from ml.data import cache, db, migrate, store
from ml.instruments import master
from ml.jobs import queue, worker
from ml.news import gdelt
from ml.news.entity import general_profile, link_general_news
from ml.news.finbert import FinBertUnavailable
from ml.news.ingest import gdelt_context, ingest_news
from ml.news.preprocessing import news_id_for
from ml.news.providers import news_provider_for
from ml.providers import http

ROWS = [json.loads(line) for line in (Path(__file__).parent / "fixtures" / "gdelt_gal_sample.jsonl").read_text(encoding="utf-8").splitlines()]
NOW = datetime(2026, 12, 20, 15, 20, tzinfo=timezone.utc)      # newest complete quarter hour: 15:00
SENTIMENT = {"label": "neutral", "positive_probability": 0.2, "neutral_probability": 0.7, "negative_probability": 0.1, "sentiment_score": 0.1, "confidence": 0.7,
             "model": "ProsusAI/finBERT", "model_version": "t"}


def packed(rows):
    return gzip.compress("\n".join(json.dumps(row) for row in rows).encode())


def row(title, desc="", **fields):
    return {"date": "2026-12-20T15:02:00.000Z", "url": f"https://example.com/{abs(hash(title))}", "domain": "example.com", "outletName": "Example", "title": title, "desc": desc, "lang": "en", **fields}


def response(status=200, content=b""):
    r = requests.Response()
    r.status_code = status
    r._content, r._content_consumed = content, True
    r.headers["Content-Length"] = str(len(content))
    return r


def equity(symbol, name, venue="XNSE", tickers=None):
    iid = f"{venue}:{symbol}"
    return (master.instrument_row(iid, symbol, name, "equity", venue, country="IN", currency="INR", source="t", class_source="t", class_confidence=1),
            master.alias_rows(iid, strong=master.name_aliases(name), tickers=[symbol] if tickers is None else tickers))


def coin(base, name):
    iid = f"CRYPTO:{base}-USDT"
    return (master.instrument_row(iid, f"{base}USDT", f"{base} / USDT", "crypto", "BINANCE", currency="USDT", source="t", class_source="t", class_confidence=1),
            master.alias_rows(iid, strong=[name], tickers=[base]))


def linked(instrument, title, desc=""):
    """Whether general news with this headline is linked to the instrument (an (instrument row, alias rows) pair)."""
    master_row, aliases = instrument
    return bool(link_general_news(title, desc, {master_row["instrument_id"]: general_profile({**master_row, "aliases": aliases})}))


class NameMatchingTests(unittest.TestCase):
    def test_company_names_in_market_news(self):
        self.assertTrue(linked(equity("RELIANCE", "RELIANCE INDUSTRIES LTD"), "Mukesh Ambani's Reliance Industries signs supply deal"))
        self.assertTrue(linked(equity("INFY", "INFOSYS LIMITED"), "Infosys slides 3% as brokerages cut estimates", "The stock dragged the Nifty lower."))
        self.assertTrue(linked(equity("MARUTI", "MARUTI SUZUKI INDIA LTD."), "Maruti Suzuki to raise prices in January"))
        self.assertTrue(linked(equity("TCS", "TATA CONSULTANCY SERV LT"), "TCS to consider third interim dividend with Q3 results"))

    def test_parts_of_other_names_are_not_linked(self):
        bank = equity("BANKINDIA", "BANK OF INDIA")
        self.assertTrue(linked(bank, "Stocks to watch today", "Lupin, BEML, Bank of India and others will be in focus."))
        for title in ("Reserve Bank of India keeps repo rate unchanged, stocks rise", "State Bank of India shares hit record high", "Union Bank Of India Q3 Profit Jumps"):
            self.assertFalse(linked(bank, title), title)
        self.assertFalse(linked(bank, "Six detained in Bank of Maharashtra fraud", "Around Rs 15 crore was frozen."))
        self.assertFalse(linked(equity("INDIANB", "INDIAN BANK"), "South Indian Bank shares rally after results"))
        self.assertFalse(linked(equity("TRENT", "TRENT LTD"), "Trent Alexander-Arnold is worth every crore, say investors"))
        self.assertFalse(linked(equity("IDEA", "VODAFONE IDEA LIMITED"), "AMTD IDEA concludes plan of cash dividend"))

    def test_names_that_are_ordinary_words_need_a_market_story(self):
        target = equity("TGT", "TARGET CORP", "XNYS")
        self.assertFalse(linked(target, "Brokerages Raise Target Price On Three Stocks To Buy"))
        self.assertFalse(linked(target, "Target of protests was a local office, police said"))
        self.assertTrue(linked(target, "Target shares fall after weak holiday sales"))
        avalanche = coin("AVAX", "Avalanche")
        self.assertFalse(linked(avalanche, "Avalanche kills three skiers in the Alps"))
        self.assertFalse(linked(avalanche, "Colorado Avalanche win again in overtime", "The arena accepts bitcoin."))
        self.assertTrue(linked(avalanche, "Avalanche token rises 8% as crypto market recovers"))
        self.assertFalse(linked(coin("OP", "Optimism"), "Optimism over crypto rules lifts bitcoin"))
        self.assertFalse(linked(equity("BSE", "BSE LIMITED"), "Sensex ends higher on the BSE as investors return"))      # the exchange, not the company

    def test_to_share_something_is_not_a_market_story(self):
        titan, trent, sol = equity("TITAN", "TITAN COMPANY LIMITED"), equity("TRENT", "TRENT LTD"), coin("SOL", "Solana")
        titan[1].extend(master.alias_rows("XNSE:TITAN", strong=["Titan"]))
        for asset, title, desc in ((titan, "Attack on Titan shares final trailer", ""), (titan, "Attack on Titan film draws investors", ""), (titan, "Titan shares a new teaser with fans", ""),
                                   (trent, "Trent shares photo with Liverpool fans", ""), (trent, "Trent delights fans", "The defender shares his secret."),
                                   (sol, "Solana Beach Police warn of crypto ATM scam", ""), (sol, "Solana Beach man loses savings", "The token scam used bitcoin.")):
            self.assertFalse(linked(asset, title, desc), title)
        for asset, title, desc in ((titan, "Titan shares fall 3% after weak quarter", ""), (titan, "Titan shares: what to do now?", ""), (titan, "Titan share price hits record", ""),
                                   (titan, "Fund buys 2 lakh shares of Titan", ""), (trent, "Trent shares in focus today", ""), (trent, "Trent slips", "Its shares lost 2 percent on Monday."),
                                   (trent, "Trent, other retail shares", ""), (trent, "Trent shares sharply higher", ""), (sol, "Solana token rises", "")):
            self.assertTrue(linked(asset, title, desc), title)

    def test_tickers_need_a_market_story_and_normal_case(self):
        self.assertFalse(linked(coin("ACT", "Act I The AI Prophecy"), "NEW ACT ON CRYPTO PASSED BY SENATE"))
        self.assertFalse(linked(coin("NEAR", "NEAR Protocol"), "Bitcoin is near 50,000 dollars"))
        self.assertFalse(linked(coin("BTC", "Bitcoin"), "CF drug shortage flagged", "BTC Pharma's products are expected to be in short supply."))
        self.assertTrue(linked(coin("SOL", "Solana"), "Crypto update: SOL leads gains"))

    def test_other_coins_that_start_with_the_same_name(self):
        self.assertFalse(linked(coin("BTC", "Bitcoin"), "Bitcoin Cash jumps after upgrade"))
        self.assertFalse(linked(coin("ETH", "Ethereum"), "Ethereum Classic hashrate rises"))
        self.assertTrue(linked(coin("BTC", "Bitcoin"), "Zelensky signs law to legalize bitcoin"))

    def test_weak_aliases_need_a_market_noun_and_respect_exclusions(self):
        iid = "XNSE:RELIANCE"
        profile = {iid: general_profile({"instrument_id": iid, "asset_class": "equity", "name": "Reliance Industries",
                                         "aliases": [{"alias": "Reliance Industries", "kind": "strong"}, {"alias": "Reliance", "kind": "weak"}, {"alias": "Reliance Power", "kind": "exclude"}]})}
        self.assertEqual(link_general_news("Reliance shares gain 2% on Friday", "", profile)[0]["mapping_method"], "weak_alias")
        for title in ("Reliance on imported oil hurts investors", "Reliance Power shares hit upper circuit"):
            self.assertEqual(link_general_news(title, "", profile), [], title)
        with patch.object(config, "ENTITY_MIN_CONFIDENCE", 0.8):
            self.assertEqual(link_general_news("Reliance shares gain 2% on Friday", "", profile), [])


class ParsingTests(unittest.TestCase):
    def test_recorded_rows_are_filtered(self):
        titles = [r["title"] for r in gdelt.parse_file(packed(ROWS), NOW)]
        self.assertIn("3 Things Bitcoin Needs for a 2027 Comeback", titles)                                      # outlet suffix removed
        self.assertIn("GQG Partners sells Rs 6,702 crore stake in Adani Enterprises", titles)
        self.assertFalse([t for t in titles if "Share Price" in t or "Caribbean" in t or "Streetwise" in t or "Freitagmittag" in t])     # quote page, old page, archive, German
        self.assertEqual(len(titles), 8)

    def test_time_is_the_crawl_minute_not_the_date_field(self):
        parsed = gdelt.parse_file(packed([row("Bitcoin falls below a key level", date="2026-12-20T09:00:00.000Z")]), NOW)
        self.assertEqual(parsed[0]["seen_at"], NOW)

    def test_untrusted_content(self):
        parsed = gdelt.parse_file(packed([row("Bitcoin <b>falls</b> below a key level"), row("Bitcoin link that is not a web page", url="javascript:alert(1)")]), NOW)
        self.assertEqual([r["title"] for r in parsed], ["Bitcoin falls below a key level"])
        for broken in (b"not gzip", packed(ROWS)[:200], gzip.compress(b"<html></html>")):
            with self.assertRaises(gdelt.MalformedResponse):
                gdelt.parse_file(broken, NOW)
        with patch.object(config, "GDELT_MAX_UNCOMPRESSED_BYTES", 1000), self.assertRaises(gdelt.MalformedResponse):
            gdelt.parse_file(packed(ROWS), NOW)


class GdeltTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.files, self.calls = {}, []
        self.finbert = patch("ml.news.ingest.get_news_analysis_service")
        self.patches = [patch.object(config, "DB_PATH", Path(self.tmp.name) / "g.sqlite3"), patch.dict(os.environ, {"AVENTRA_GDELT": "0", "ALPHAVANTAGE_API_KEY": "", "AVENTRA_DEFAULT_WATCHLIST": ""}),
                        patch("ml.data.store.now_utc", side_effect=lambda: self.now), patch.object(requests.Session, "get", side_effect=self.get), patch("ml.news.gdelt.time.sleep")]
        self.now = NOW
        for p in self.patches:
            p.start()
        self.finbert.start().return_value.analyze_many.side_effect = lambda texts: [dict(SENTIMENT) for _ in texts]
        migrate.upgrade()
        self.reset()
        pairs = [equity("ADANIENT", "ADANI ENTERPRISES LIMITED"), equity("INDIANB", "INDIAN BANK"), equity("WIPRO", "WIPRO LTD"), coin("BTC", "Bitcoin")]
        fund = master.instrument_row("MF-IN:1", "1", "Some Fund - Direct Growth", "mutual_fund", "AMFI", source="t", class_source="t", class_confidence=1)
        store.upsert_instruments([p[0] for p in pairs] + [fund], [alias for p in pairs for alias in p[1]])

    def tearDown(self):
        self.finbert.stop()
        for p in self.patches:
            p.stop()
        self.reset()
        db.dispose_engines()
        self.tmp.cleanup()

    def reset(self):
        """A new process: nothing in memory."""
        http.reset_state()
        cache.invalidate()
        gdelt.clear_memory()

    def get(self, url, **_):
        stamp = re.search(r"(\d{12})00\.gal", url)[1]
        self.calls.append(stamp)
        answer = self.files.get(stamp)
        if isinstance(answer, Exception):
            raise answer
        return answer if isinstance(answer, requests.Response) else response(404) if answer is None else response(content=answer)

    def context(self, iid, **kwargs):
        return gdelt_context(store.get_instrument(iid), **kwargs)


class ContextTests(GdeltTestCase):
    def test_articles_with_seen_time_sentiment_and_attribution(self):
        self.files = {"202612201502": packed(ROWS)}
        context = self.context("XNSE:ADANIENT")
        self.assertEqual((context["status"], context["reason"], len(context["items"])), ("ok", None, 2))
        item = context["items"][0]
        self.assertEqual((item["seen_at"], item["published_at"], item["published_at_basis"]), ("2026-12-20T15:02:00Z", "2026-12-20T15:02:00Z", "gdelt_first_seen"))
        self.assertEqual(item["sentiment"]["model"], "ProsusAI/finBERT")
        self.assertEqual(context["attribution"], {"text": "Source: The GDELT Project", "url": "https://www.gdeltproject.org/"})
        self.assertEqual((context["searched_from"], context["searched_to"]), ("2026-12-20T14:48:00Z", "2026-12-20T15:03:00Z"))
        with db.get_engine().connect() as conn:                                                                   # only matched rows are stored
            self.assertEqual(len(conn.execute(db.news.select()).all()), 2)

    def test_no_article_is_not_the_same_as_a_failed_source(self):
        self.files = {"202612201502": packed(ROWS)}
        found_nothing = self.context("XNSE:WIPRO")
        self.assertEqual((found_nothing["status"], found_nothing["reason"], found_nothing["items"]), ("no_relevant_news", None, []))
        self.assertIn("2026-12-20T14:48:00Z", found_nothing["message"])
        self.reset()
        self.files = {"202612201502": requests.ConnectionError("down"), "202612201447": packed(ROWS)}
        failed = self.context("XNSE:INDIANB")
        self.assertEqual((failed["status"], failed["reason"], failed["searched_from"]), ("unavailable", "NEWS_SOURCE_FAILED", None))

    def test_a_failed_source_keeps_earlier_articles_but_says_so(self):
        self.files = {"202612201502": packed(ROWS)}
        self.context("CRYPTO:BTC-USDT")
        self.reset()
        self.now, self.files = NOW + timedelta(hours=5), {f"202612202{h}{m}": response(503) for h in range(2) for m in ("02", "17", "32", "47")}
        context = self.context("CRYPTO:BTC-USDT")
        self.assertEqual((context["status"], context["reason"], context["searched_to"]), ("stale_cache", "NEWS_SOURCE_FAILED", "2026-12-20T15:03:00Z"))
        self.assertTrue(context["items"])

    def test_a_partly_read_quarter_hour_counts_as_not_searched(self):
        self.files = {"202612201501": packed(ROWS), "202612201502": response(500)}
        self.assertEqual(self.context("XNSE:ADANIENT")["periods"], [])

    def test_gaps_are_visible_in_the_periods(self):
        self.files = {"202612201502": packed(ROWS), "202612201417": packed(ROWS), "202612201402": packed(ROWS)}
        context = self.context("XNSE:WIPRO")
        self.assertEqual(context["periods"], [{"from": "2026-12-20T13:48:00Z", "to": "2026-12-20T14:18:00Z"}, {"from": "2026-12-20T14:48:00Z", "to": "2026-12-20T15:03:00Z"}])
        self.assertEqual(context["searched_from"], "2026-12-20T14:48:00Z")

    def test_unsupported_disabled_and_test_instruments_never_use_the_network(self):
        self.assertEqual(self.context("MF-IN:1")["reason"], "NO_NEWS_PROVIDER_FOR_ASSET")
        self.assertEqual(gdelt_context({"instrument_id": "TEST:DEMO", "asset_class": "equity", "name": "Aventra Demo Asset"})["reason"], "NO_NEWS_PROVIDER_FOR_ASSET")
        with patch.dict(os.environ, {"AVENTRA_GDELT": "off"}):
            self.assertEqual(self.context("CRYPTO:BTC-USDT")["reason"], "GDELT_DISABLED")
        self.assertEqual(self.context("CRYPTO:BTC-USDT", on_demand=False)["reason"], "NOT_SEARCHED_YET")
        self.assertEqual(self.calls, [])

    def test_unexpected_errors_and_a_missing_model_do_not_fail_an_analysis(self):
        self.files = {"202612201502": packed(ROWS)}
        with patch("ml.news.gdelt.stored_items", side_effect=RuntimeError("bug")), self.assertLogs("ml.news.ingest", level="ERROR"):
            self.assertEqual(self.context("XNSE:ADANIENT")["reason"], "INTERNAL_ERROR")
        with patch("ml.news.ingest.get_news_analysis_service", side_effect=FinBertUnavailable("forced")):
            context = self.context("XNSE:ADANIENT")
        self.assertEqual((context["status"], context["sentiment_status"], context["items"][0]["sentiment"]), ("ok", "unavailable", None))


class DownloadTests(GdeltTestCase):
    def test_one_download_serves_every_instrument(self):
        self.files = {"202612201502": packed(ROWS)}
        self.context("XNSE:ADANIENT")
        calls = len(self.calls)
        self.assertEqual(self.context("XNSE:INDIANB")["status"], "ok")
        self.assertEqual(self.calls[calls:].count("202612201502"), 0)

    def test_limits_on_files_bytes_and_seconds(self):
        full = {f"{(NOW - timedelta(minutes=18 + 15 * i)):%Y%m%d%H%M}": packed(ROWS) for i in range(24)}
        bitcoin = [store.get_instrument("CRYPTO:BTC-USDT")]
        self.files = full
        size = len(packed(ROWS))
        for limits, reason in (({"files": 3, "bytes": 10**9, "seconds": 30}, "files"), ({"files": 99, "bytes": size * 3, "seconds": 30}, "bytes")):
            self.reset()
            report = gdelt.refresh(bitcoin, hours=6, limits=limits)
            self.assertEqual(report["stopped_by"], reason)
            self.assertLessEqual(report["bytes"], size * 3)
        self.reset()
        started = time.monotonic()
        with patch.object(requests.Session, "get", side_effect=lambda *_a, **_k: (time_passes(0.2), response(404))[1]):
            self.assertEqual(gdelt.refresh(bitcoin, hours=6, limits={"files": 99, "bytes": 10**9, "seconds": 0.5})["stopped_by"], "seconds")
        self.assertLess(time.monotonic() - started, 5)

    def test_a_broken_file_does_not_block_older_ones(self):
        self.files = {"202612201502": b"broken", "202612201447": packed(ROWS)}
        report = gdelt.refresh([store.get_instrument("CRYPTO:BTC-USDT")], hours=1, limits=config.GDELT_WORKER_LIMITS)
        self.assertEqual((report["slots"], report["error"] is not None), (1, True))

    def test_the_earliest_sighting_of_an_article_is_kept(self):
        self.files = {"202612201502": packed(ROWS), "202612201402": packed(ROWS)}
        self.assertEqual({i["seen_at"] for i in self.context("XNSE:ADANIENT")["items"]}, {"2026-12-20T14:02:00Z"})


class SeparationTests(GdeltTestCase):
    """GDELT rows must not change the existing news branch, and with it correlation and risk."""

    def test_rows_never_enter_the_news_of_an_analysis(self):
        self.files = {"202612201502": packed(ROWS)}
        self.assertEqual(self.context("XNSE:ADANIENT")["status"], "ok")
        self.assertEqual(news_provider_for(store.get_instrument("XNSE:ADANIENT"))[0], None)
        for iid in ("XNSE:ADANIENT", "CRYPTO:BTC-USDT"):
            self.context(iid)
            report = ingest_news(iid, store.get_instrument(iid))
            self.assertEqual((report["status"], report["items"], report["window_start"]), ("unavailable", [], None))

    def test_the_same_headline_from_alpha_vantage_is_still_stored_and_served(self):
        self.files = {"202612201502": packed(ROWS)}
        self.context("CRYPTO:BTC-USDT")
        title, source = "Bitcoin Wallet Casa Warns Phishing Attacks After Customer Data Leak", "Cointelegraph"
        article = {"news_id": news_id_for(title, source), "headline": title, "summary": None, "source": source, "url": "https://example.com/casa", "published_at": "2026-12-20T10:00:00Z",
                   "instrument_ids": ["CRYPTO:BTC-USDT"], "provider": "alpha_vantage_news", "is_demo": False}
        older = {**article, "news_id": news_id_for("Bitcoin steadies", source), "headline": "Bitcoin steadies", "url": "https://example.com/older", "published_at": "2026-12-19T10:00:00Z", "instrument_ids": []}
        with patch("ml.news.providers.AlphaVantageNewsProvider.search", return_value=[article, older]):
            report = ingest_news("CRYPTO:BTC-USDT", store.get_instrument("CRYPTO:BTC-USDT"))
        self.assertEqual({i["provider"] for i in report["items"]}, {"alpha_vantage_news"})
        self.assertEqual(report["window_start"], "2026-12-19T10:00:00Z")
        cache.invalidate()
        stored = ingest_news("CRYPTO:BTC-USDT", store.get_instrument("CRYPTO:BTC-USDT"))                      # no key: stored articles, still without GDELT
        self.assertEqual((stored["status"], [i["published_at"] for i in stored["items"]]), ("stale_cache", ["2026-12-20T10:00:00Z", "2026-12-19T10:00:00Z"]))


class WorkerTests(GdeltTestCase):
    def test_polling_is_opt_in_and_runs_once_per_quarter_hour_for_all_instruments(self):
        store.record_listing_snapshot("binance", 1, None, "ok")
        self.assertNotIn("refresh_gdelt", worker.schedule())
        watchlist = "XNSE:ADANIENT,XNSE:INDIANB,CRYPTO:BTC-USDT"
        with patch.dict(os.environ, {"AVENTRA_GDELT": "1", "AVENTRA_DEFAULT_WATCHLIST": watchlist}):
            self.assertEqual(worker.schedule().get("refresh_gdelt"), 1)
            self.assertNotIn("refresh_gdelt", worker.schedule())
            self.files = {"202612201502": packed(ROWS)}
            job = queue.claim("w", types={"refresh_gdelt"})
            self.assertEqual(worker.run_job(job), "done")
        self.assertEqual(self.calls.count("202612201502"), 1)
        for iid in watchlist.split(","):
            self.assertEqual(self.context(iid, on_demand=False)["status"], "ok", iid)

    def test_daily_download_allowance(self):
        with patch.dict(os.environ, {"AVENTRA_DEFAULT_WATCHLIST": "CRYPTO:BTC-USDT"}):
            self.files = {"202612201502": packed(ROWS)}
            gdelt.refresh_tracked(1)
            self.assertEqual(gdelt.bytes_today(), len(packed(ROWS)))
            with patch.object(config, "GDELT_DAILY_BYTES", 100):
                self.assertEqual(gdelt.refresh_tracked(1)["stopped_by"], "daily_bytes")


def time_passes(seconds, _sleep=time.sleep):
    _sleep(seconds)


if __name__ == "__main__":
    unittest.main()
