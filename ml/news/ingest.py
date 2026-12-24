"""News branch of the pipeline: fetch → clean/dedupe → entity linking → FinBERT → store (keyed by instrument_id)."""
from __future__ import annotations

import json
import logging

from ml import config
from ml.data import cache, store
from ml.news import gdelt
from ml.news.entity import link_entities
from ml.news.finbert import FinBertUnavailable, get_news_analysis_service
from ml.news.preprocessing import clean_text, deduplicate
from ml.news.providers import GdeltGalProvider, NewsProviderError, news_provider_for
from ml.providers.base import ProviderError

logger = logging.getLogger(__name__)
SENTIMENT_KEYS = ("label", "positive_probability", "neutral_probability", "negative_probability", "sentiment_score", "confidence", "model", "model_version")
TEST_PROVIDER = "aventra_demo_dataset"


def _from_store(instrument_id: str) -> list[dict]:
    items = []
    # GDELT rows live in the same tables but never belong to the news of an analysis (gdelt_context); they must not use up the limit either.
    for row in store.load_news(instrument_id, limit=200 + gdelt.stored_count(instrument_id)):
        if row["provider"] == gdelt.PROVIDER or len(items) == 200:
            continue
        sentiment = {key: row[key] for key in SENTIMENT_KEYS} if row.get("label") else None
        items.append({
            "news_id": row["news_id"], "headline": row["headline"], "summary": row["summary"], "source": row["source"], "url": row["url"],
            "published_at": row["published_at"], "provider": row["provider"], "is_demo": row["provider"] == TEST_PROVIDER, "sentiment": sentiment,
            "links": [{"instrument_id": row["instrument_id"], "entity_match_confidence": row["entity_match_confidence"], "mapping_method": row["mapping_method"]}],
        })
    return items


def _cached_demo_sentiment() -> dict[str, dict]:
    path = config.DEMO_DIR / "sentiment.json"
    if not path.is_file():
        return {}
    return {item["news_id"]: item for item in json.loads(path.read_text(encoding="utf-8"))["items"]}


def ingest_news(instrument_id: str, instrument: dict) -> dict:
    """instrument: master row (needs `name`, `symbol`, aliases via entity linking)."""
    provider, reason = news_provider_for(instrument)
    if provider is None:
        return {"provider": None, "is_demo": False, "fetched_at": store.now_iso(), "status": "unavailable", "message": f"News context unavailable: {reason}",
                "items": [], "duplicates_removed": 0, "sentiment_status": "not_applicable", "reason": "NO_NEWS_PROVIDER_FOR_ASSET", "window_start": None}
    report = {"provider": provider.name, "is_demo": provider.is_demo, "fetched_at": store.now_iso(), "status": "ok", "message": None, "window_start": None}
    try:
        raw = cache.get_or_set(f"news:{instrument_id}", config.NEWS_CACHE_SECONDS, lambda: provider.search(instrument))
    except (NewsProviderError, ProviderError) as error:
        logger.warning("News provider failed for %s: %s", instrument_id, error)
        items = _from_store(instrument_id)
        report.update(status="stale_cache" if items else "unavailable", message="Live news provider unavailable; showing previously stored news." if items else f"News context unavailable: {error}")
        report["items"], report["duplicates_removed"] = items, 0
        report["sentiment_status"] = "stored" if items else "unavailable"
        return report

    # Start of the period this fetch covers (before linking): older stored articles have gaps, so counts per day are only valid from here on.
    report["window_start"] = min((item["published_at"] for item in raw), default=None)
    cleaned = [{**item, "headline": clean_text(item["headline"]), "summary": clean_text(item.get("summary")) or None} for item in raw]
    items, removed = deduplicate(cleaned)
    linked = []
    for item in items:
        item["links"] = link_entities(item["headline"], item.get("summary") or "", item.get("instrument_ids"), candidates=[instrument_id])
        if any(link["instrument_id"] == instrument_id for link in item["links"]):
            linked.append(item)
    report["duplicates_removed"] = removed
    report["unlinked_dropped"] = len(items) - len(linked)
    store.upsert_news(linked)

    known = store.sentiment_for([item["news_id"] for item in linked])
    missing = [item for item in linked if item["news_id"] not in known]
    report["sentiment_status"] = "ok"
    if missing:
        try:
            results = get_news_analysis_service().analyze_many([item["headline"] for item in missing])
            fresh = {item["news_id"]: result for item, result in zip(missing, results) if result}
        except FinBertUnavailable:
            fresh = {}
            cached = _cached_demo_sentiment() if provider.is_demo else {}
            for item in missing:
                if item["news_id"] in cached:
                    fresh[item["news_id"]] = cached[item["news_id"]]
            report["sentiment_status"] = "cached_demo_outputs" if fresh else "unavailable"
            report["message"] = "FinBERT is unavailable; " + ("using stored FinBERT outputs for the test headlines." if fresh else "news sentiment could not be computed.")
        store.upsert_sentiment(fresh)
        known.update(store.sentiment_for(list(fresh)))
    for item in linked:
        row = known.get(item["news_id"])
        item["sentiment"] = {key: row[key] for key in SENTIMENT_KEYS} if row else None
    # Previously stored articles (older than the provider's search window) keep their context for older anomalies.
    fresh_ids = {item["news_id"] for item in linked}
    history = [item for item in _from_store(instrument_id) if item["news_id"] not in fresh_ids and item["is_demo"] == provider.is_demo]
    report["fresh_count"], report["stored_history_count"] = len(linked), len(history)
    report["items"] = sorted(linked + history, key=lambda item: item["published_at"], reverse=True)
    return report


# ------------------------------------------------------------------------------------------------ GDELT context (adaptive layer only)
def gdelt_context(instrument: dict, on_demand: bool = True) -> dict:
    """GDELT headlines about one instrument with FinBERT sentiment, for the additional sentiment signals only. Never raises.

    The items have the shape of `ingest_news` items plus `seen_at` and `published_at_basis: "gdelt_first_seen"`: their `published_at` equals
    `seen_at`, the time at which GDELT saw the article. They must not reach correlation, risk or the news list of an analysis.

    status  ok | no_relevant_news (searched, nothing found) | stale_cache (the source failed; earlier articles) | unavailable
    reason  null, or GDELT_DISABLED | NO_NEWS_PROVIDER_FOR_ASSET | NEWS_SOURCE_FAILED | NOT_SEARCHED_YET | INTERNAL_ERROR
    searched_from / searched_to  the latest continuous searched period; `periods` lists all of them. Outside them nothing may be concluded.
    """
    context = {"provider": gdelt.PROVIDER, "status": "unavailable", "reason": None, "message": None, "items": [], "searched_from": None, "searched_to": None, "periods": [],
               "attribution": gdelt.ATTRIBUTION, "published_at_basis": gdelt.PUBLISHED_AT_BASIS, "fetched_at": store.now_iso(), "sentiment_status": "not_applicable"}
    try:
        return _gdelt_context(context, instrument, on_demand)
    except Exception:      # an additional signal must never fail an analysis
        logger.exception("GDELT context failed for %s", instrument.get("instrument_id"))
        return {**context, "status": "unavailable", "items": [], "reason": "INTERNAL_ERROR", "message": "News context unavailable: the GDELT search failed unexpectedly."}


def _gdelt_context(context: dict, instrument: dict, on_demand: bool) -> dict:
    iid = instrument["instrument_id"]
    if config.gdelt_mode() == "off":
        return {**context, "reason": "GDELT_DISABLED", "message": "News context unavailable: the GDELT source is switched off (AVENTRA_GDELT=off)."}
    if not gdelt.supported(instrument):
        return {**context, "reason": "NO_NEWS_PROVIDER_FOR_ASSET", "message": "News context unavailable: this instrument has no name that can be searched reliably in general news."}
    provider, run = GdeltGalProvider(), {"error": None}
    if on_demand:
        run = cache.get_or_set(f"gdelt:{iid}", config.GDELT_RETRY_SECONDS, lambda: (provider.search(instrument), provider.last_run)[1])
    items, cut = gdelt.stored_items(iid)
    searched = gdelt.periods(gdelt.searched_slots(iid))
    if cut:            # older stored articles were left out, so nothing is claimed about the time before
        searched = [{**period, "from": max(period["from"], cut)} for period in searched if period["to"] > cut]
    if not searched:
        failed = run["error"] is not None
        return {**context, "reason": "NEWS_SOURCE_FAILED" if failed else "NOT_SEARCHED_YET",
                "message": f"News context unavailable: {run['error']}" if failed else "News context unavailable: no period has been searched for this instrument yet."}
    context.update(periods=searched, searched_from=searched[-1]["from"], searched_to=searched[-1]["to"])
    outdated = (store.now_utc() - store.utc(searched[-1]["to"])).total_seconds() > config.GDELT_FRESH_MINUTES * 60
    if outdated and not items:
        return {**context, "reason": "NEWS_SOURCE_FAILED" if run["error"] else "NOT_SEARCHED_YET",
                "message": f"News context unavailable: the latest search ended at {searched[-1]['to']} and found no article." + (f" {run['error']}" if run["error"] else "")}
    context["status"] = "stale_cache" if outdated else "ok" if items else "no_relevant_news"
    if outdated:
        context["reason"] = "NEWS_SOURCE_FAILED" if run["error"] else "NOT_SEARCHED_YET"
        context["message"] = f"GDELT was last searched up to {searched[-1]['to']}; showing the articles found until then."
    elif not items:
        context["message"] = f"GDELT was searched from {searched[-1]['from']} to {searched[-1]['to']}; no article about this instrument was found."
    if not items:
        return context

    known = store.sentiment_for([item["news_id"] for item in items])
    missing = [item for item in items if item["news_id"] not in known]
    context["sentiment_status"] = "ok"
    if missing:
        try:
            results = get_news_analysis_service().analyze_many([item["headline"] for item in missing])
            store.upsert_sentiment({item["news_id"]: result for item, result in zip(missing, results) if result})
            known = store.sentiment_for([item["news_id"] for item in items])
        except FinBertUnavailable:
            context["sentiment_status"] = "partial" if known else "unavailable"
    for item in items:
        row = known.get(item["news_id"])
        item["sentiment"] = {key: row[key] for key in SENTIMENT_KEYS} if row else None
    return {**context, "items": items}
