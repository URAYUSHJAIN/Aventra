"""Sentiment dynamics: how strong is the current news tone, how fast does it change, and is the number of articles unusual?

Works on articles that FinBERT has already scored. When the asset has no permitted news source, headlines found by GDELT are used
here and only here: they never enter the correlation or the risk score, and their times are the times at which GDELT saw the article.
"""
from __future__ import annotations

import logging
import math

import numpy as np
import pandas as pd

from ml import config

logger = logging.getLogger(__name__)
DAY = pd.Timedelta(days=1)
MAX_ARTICLES = 10
NO_VOLUME = {"status": "insufficient_history", "bin_hours": None, "current": None, "baseline_mean": None, "baseline_bins": None, "spike": None, "limit": None}


def _utc(value) -> pd.Timestamp:
    ts = pd.Timestamp(value)
    return ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")


def _iso(ts) -> str:
    return _utc(ts).strftime("%Y-%m-%dT%H:%M:%SZ")


def polarity(times: list[pd.Timestamp], scores: list[float], at: pd.Timestamp, half_life_hours: float = config.POLARITY_HALF_LIFE_HOURS,
             window_hours: float = config.POLARITY_WINDOW_HOURS) -> float | None:
    """P(t) = sum s_i 2^-(age_i / half-life) / sum 2^-(age_i / half-life) over the articles of the last `window_hours`; None without articles."""
    pairs = [((at - t).total_seconds() / 3600, s) for t, s in zip(times, scores) if pd.Timedelta(0) <= at - t <= pd.Timedelta(hours=window_hours)]
    if not pairs:
        return None
    weights = [2.0 ** (-age / half_life_hours) for age, _ in pairs]
    return float(sum(w * s for w, (_, s) in zip(weights, pairs)) / sum(weights))


def volume_spike(times: list[pd.Timestamp], window_start, at: pd.Timestamp) -> dict:
    """Articles in the newest bin against the bins before it. Only the period the source really covered (from `window_start`) counts."""
    if window_start is None:
        return dict(NO_VOLUME)
    covered = (at - _utc(window_start)).total_seconds() / 3600
    needed = config.SPIKE_MIN_BINS + 1
    hours = next((h for h in (24, 3) if covered >= needed * h), None)
    if hours is None:
        return dict(NO_VOLUME)
    bins = min(config.SPIKE_BASELINE_BINS, int(covered // hours) - 1)
    ages = [int((at - t).total_seconds() // (hours * 3600)) for t in times if t <= at]
    current, past = ages.count(0), [ages.count(k) for k in range(1, bins + 1)]
    mean = float(np.mean(past))
    limit = max(float(config.SPIKE_MIN_ARTICLES), mean + config.SPIKE_SIGMA * math.sqrt(max(mean, 1.0)))
    return {"status": "ok", "bin_hours": hours, "current": current, "baseline_mean": round(mean, 2), "baseline_bins": bins, "spike": current >= limit, "limit": round(limit, 1)}


def pump_pattern(return_z: float | None, volume_z: float | None, news_spike: bool | None, velocity: float | None) -> dict:
    """Checklist of conditions that occur together in promoted price rises. Not a detection; a missing input stays unknown."""
    def reached(value, minimum):
        return None if value is None or np.isnan(value) else bool(value >= minimum)
    conditions = [
        {"name": "price_up", "label": f"Price rise of {config.PUMP_MIN_Z:g} or more robust z", "met": reached(return_z, config.PUMP_MIN_Z)},
        {"name": "volume_up", "label": f"Volume of {config.PUMP_MIN_Z:g} or more robust z", "met": reached(volume_z, config.PUMP_MIN_Z)},
        {"name": "news_spike", "label": "News volume spike", "met": news_spike},
        {"name": "sentiment_rise", "label": f"Sentiment rising by {config.PUMP_MIN_VELOCITY:g} or more per day", "met": reached(velocity, config.PUMP_MIN_VELOCITY)}]
    return {"met": sum(c["met"] is True for c in conditions), "of": len(conditions), "conditions": conditions}


def dynamics(times: list[pd.Timestamp], scored: list[tuple[pd.Timestamp, float]], at: pd.Timestamp, window_start) -> dict:
    """times: every relevant article; scored: those with a sentiment score."""
    when, scores = [t for t, _ in scored], [s for _, s in scored]
    now, before = polarity(when, scores, at), polarity(when, scores, at - DAY)
    covered = None if window_start is None else _utc(window_start)
    series = []
    for k in range(config.SENTIMENT_SERIES_DAYS - 1, -1, -1):
        point = at - k * DAY
        value = polarity(when, scores, point)
        series.append({"at": _iso(point), "polarity": None if value is None else round(value, 4),
                       # A day outside the period the source covered has an unknown number of articles, not zero.
                       "articles": sum(point - DAY < t <= point for t in times) if covered is not None and covered <= point - DAY else None})
    return {"polarity": None if now is None else round(now, 4), "velocity_per_day": None if now is None or before is None else round(now - before, 4),
            "articles_72h": sum(pd.Timedelta(0) <= at - t <= pd.Timedelta(hours=config.POLARITY_WINDOW_HOURS) for t in times),
            "volume": volume_spike(times, window_start, at), "series": series}


def _gdelt(instrument: dict) -> dict | None:
    """GDELT context of the news branch, or None when that source does not exist or fails."""
    try:
        from ml.news.ingest import gdelt_context
    except ImportError:
        return None
    try:
        return gdelt_context(instrument)
    except Exception:
        logger.exception("GDELT context failed for %s", instrument["instrument_id"])
        return None


def _score(item: dict) -> float | None:
    sentiment = item.get("sentiment")
    value = sentiment.get("sentiment_score") if isinstance(sentiment, dict) else None
    return None if value is None else float(value)


def _period(start, end) -> str:
    return " and ".join(f"{t.day} {t.strftime('%b %Y, %H:%M')} UTC" for t in (_utc(start), _utc(end)))


def _nothing_found(block: dict, window_start, at: pd.Timestamp, failure: str | None) -> dict:
    """No article in the last 72 hours: is that known, known for a shorter period only, or not known because the source failed?"""
    if failure:
        return {**block, "status": "unavailable", "reason": failure, "articles_72h": None}
    hours = config.POLARITY_WINDOW_HOURS
    if window_start is None:
        return {**block, "status": "no_relevant_news", "reason": "The news source returned no relevant article for this asset.", "articles_72h": None}
    if at - _utc(window_start) >= pd.Timedelta(hours=hours):
        return {**block, "status": "no_relevant_news", "reason": f"No relevant article in the last {hours} hours.", "articles_72h": 0}
    return {**block, "status": "no_relevant_news", "reason": f"No relevant article between {_period(window_start, at)}, the period that was searched.", "articles_72h": None}


def build_sentiment(instrument: dict, news: dict, return_z: float | None, volume_z: float | None, as_of=None) -> dict:
    """`sentiment` block of the adaptive layer. as_of: end of the observed period (default: when the news was fetched)."""
    at = _utc(as_of or news.get("fetched_at") or pd.Timestamp.now(tz="UTC"))
    block = {"status": "unavailable", "reason": None, "source": news.get("provider"), "as_of": _iso(at), "polarity": None, "velocity_per_day": None, "articles_72h": None,
             "volume": dict(NO_VOLUME), "series": [], "pump_pattern": pump_pattern(return_z, volume_z, None, None), "coverage": None, "attribution": None, "articles": []}
    items, window_start, stamp = news.get("items") or [], news.get("window_start"), "published_at"
    failure = (news.get("message") or "The news source could not be reached.") if news.get("status") == "stale_cache" else None      # stated beside the values of stored articles
    if news.get("status") == "unavailable":
        block["reason"] = news.get("message") or "News context unavailable."
        context = _gdelt(instrument)
        if not context:
            return block
        if context.get("searched_from"):
            block["coverage"] = {"from": context["searched_from"], "to": context.get("searched_to")}
            block["attribution"] = context.get("attribution")
        if context.get("status") not in {"ok", "no_relevant_news", "stale_cache"}:
            block["reason"] = context.get("message") or block["reason"]
            return block
        items, window_start, stamp = context.get("items") or [], context.get("searched_from"), "seen_at"
        block["source"] = "gdelt_gal"
        if as_of is None and context.get("searched_to"):
            at = _utc(context["searched_to"])
            block["as_of"] = _iso(at)
        newest = sorted((i for i in items if i.get(stamp)), key=lambda i: _utc(i[stamp]), reverse=True)[:MAX_ARTICLES]
        block["articles"] = [{k: item.get(k) for k in ("headline", "url", "source", "seen_at", "sentiment")} for item in newest]
        failure = (context.get("message") or "The latest GDELT search is outdated.") if context["status"] == "stale_cache" else None
        asked = _utc(news.get("fetched_at") or pd.Timestamp.now(tz="UTC"))
        if failure and asked - at > pd.Timedelta(hours=config.POLARITY_WINDOW_HOURS):      # too old to describe the current tone
            return {**block, "status": "unavailable", "reason": failure}
        if not items and context.get("message"):
            return {**block, "status": "unavailable" if failure else "no_relevant_news", "reason": context["message"]}

    items = [item for item in items if item.get(stamp) and _utc(item[stamp]) <= at]
    if not items:
        return _nothing_found(block, window_start, at, failure)
    times = [_utc(item[stamp]) for item in items]
    scored = [(t, _score(item)) for t, item in zip(times, items) if _score(item) is not None]
    block.update(dynamics(times, scored, at, window_start))
    spike = block["volume"]["spike"]
    block["pump_pattern"] = pump_pattern(return_z, volume_z, spike, block["velocity_per_day"])
    if not scored:
        return {**block, "status": "unavailable", "reason": "The articles have no sentiment scores because the sentiment model is unavailable."}
    if not block["articles_72h"]:
        return _nothing_found(block, window_start, at, failure)
    partial = window_start is not None and at - _utc(window_start) < pd.Timedelta(hours=config.POLARITY_WINDOW_HOURS)
    return {**block, "status": "ok", "reason": failure or (f"Only the period between {_period(window_start, at)} was searched." if partial else None)}
