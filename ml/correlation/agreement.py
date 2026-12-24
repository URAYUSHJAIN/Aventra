"""Cross-source agreement: do the aligned news and the market move point the same way?

correlate() finds news that is close in time and about the same asset; it uses the strength of the sentiment, not its sign.
This module compares the signs. A contradiction (good news with a falling price, or the reverse) is information for the
analyst, for example that the move has another background or that the news was already known. It is not an error and says
nothing about causes. Articles are weighted by temporal proximity x asset match. The result does not change the risk score.
"""
from __future__ import annotations

import math

from ml import config

NO_DIRECTION = {"forex", "rate"}      # a currency pair has two sides and a yield moves against its bond: a positive article has no defined price direction
LABELS = {
    "supports": "News sentiment and price move point the same way",
    "contradicts": "News sentiment and price move point in opposite directions",
    "neutral_news": "Aligned news has no clear tone",
    "mixed_news": "Aligned articles point in different directions",
    "small_move": "Aligned news has a clear tone, but the price move is within its normal range",
    "market_only": "No aligned news was found for this session",
    "not_applicable": "Direction cannot be compared for this asset class",
    "unavailable": "News or sentiment is unavailable for this session",
}


def weighted_sentiment(matches: list[dict]) -> tuple[float | None, int]:
    scored = [(m["components"]["temporal_proximity"] * m["components"]["asset_match"], float(m["sentiment"]["sentiment_score"])) for m in matches if m.get("sentiment")]
    total = sum(w for w, _ in scored)
    return (sum(w * s for w, s in scored) / total, len(scored)) if total > 0 else (None, len(scored))


def classify(sentiment: float | None, return_value: float | None, return_z: float | None) -> str:
    """Agreement state from a signed sentiment, the return and its robust z-score."""
    if sentiment is None or return_value is None or return_z is None or math.isnan(return_value) or math.isnan(return_z):
        return "unavailable"
    if abs(sentiment) < config.AGREEMENT_MIN_SENTIMENT:
        return "neutral_news"
    if abs(return_z) < config.AGREEMENT_MIN_RETURN_Z or return_value == 0:
        return "small_move"
    return "supports" if (sentiment > 0) == (return_value > 0) else "contradicts"


def points_both_ways(matches: list[dict]) -> bool:
    """At least one clearly positive and one clearly negative article: their mean would hide the disagreement."""
    scores = [float(m["sentiment"]["sentiment_score"]) for m in matches if m.get("sentiment")]
    return any(s >= config.AGREEMENT_MIN_SENTIMENT for s in scores) and any(s <= -config.AGREEMENT_MIN_SENTIMENT for s in scores)


def assess_agreement(correlation: dict, asset_class: str, return_value: float | None, return_z: float | None) -> dict:
    matches = correlation.get("matches") or []
    sentiment, scored = weighted_sentiment(matches)
    if correlation.get("status") == "news_unavailable":
        state = "unavailable"
    elif not matches:
        state = "market_only"
    elif asset_class in NO_DIRECTION:
        state = "not_applicable"
    else:
        state = classify(sentiment, return_value, return_z)
        if state == "neutral_news" and points_both_ways(matches):
            state = "mixed_news"
    detail = ""
    if state in {"supports", "contradicts", "small_move"}:
        detail = f" (mean sentiment {sentiment:+.2f} over {scored} article{'s' if scored != 1 else ''}, return {return_value:+.2%})"
    return {"state": state, "label": LABELS[state], "sentiment": None if sentiment is None else round(sentiment, 4), "articles_scored": scored,
            "return": None if return_value is None or math.isnan(return_value) else round(float(return_value), 6),
            "explanation": f"{LABELS[state]}{detail}.", "interpretation": "Compares directions only; it does not show that the news caused or should have caused the move."}


__all__ = ["LABELS", "assess_agreement", "classify", "points_both_ways", "weighted_sentiment"]
