"""Evidence chain and explanation (ML Pipeline §29–30, Final Plan §17).

Every item points back to the signal that produced it (market provider, detector,
news source, FinBERT, correlation, risk model). Wording is associative, never causal.
"""
from __future__ import annotations

from ml import config
from ml.data.sessions import iso
from ml.temporal.analysis import build_timeline, session_relation_text

FEATURE_TYPES = {"return_1": "price", "gap_pct": "price", "relative_return": "price", "drawdown": "price", "ma20_distance": "price", "log_volume": "volume",
                 "volatility_20": "volatility", "range_pct": "volatility", "change_bp": "rate", "volatility_bp_20": "rate", "level_distance_bp": "rate"}


PLAIN_FEATURES = {"log_volume": "trading volume", "volatility_20": "20-period volatility", "range_pct": "intraday price range", "gap_pct": "opening gap",
                  "relative_return": "return compared with the benchmark", "drawdown": "fall from its peak", "ma20_distance": "distance from the 20-period average",
                  "volatility_bp_20": "yield volatility", "level_distance_bp": "yield compared with its 20-period average"}


def _what(assessment: dict, asset_name: str) -> str:
    """Headline sentence. It only says an alert-level deviation happened when the detector flagged the day."""
    features, date = assessment["anomaly"]["contributing_features"], assessment["trading_date"]
    if not features:
        return f"No behavioural dimension of {asset_name} deviated beyond 2 robust standard deviations on {date}."
    if assessment["anomaly"]["is_anomaly"]:
        return f"{asset_name} showed behaviour that deviated from its own historical baseline on {date}."
    names = [f["feature"] for f in features]
    if "return_1" in names or "change_bp" in names:      # the price (or yield) change itself was unusual
        start = f"{asset_name} moved more than usual on {date}"
    else:
        start = f"{asset_name}'s {PLAIN_FEATURES.get(names[0], features[0].get('label', names[0]))} was unusual on {date}"
    # Names the fixed limit only: a build-up or the adaptive limit can still raise its own alert on the same day.
    return f"{start}, but its anomaly score stayed below the fixed limit of {config.ANOMALY_THRESHOLD:.2f}."


def build_evidence(assessment: dict, market_source: dict | str, change_points: list[str]) -> list[dict]:
    """Time-ordered evidence. Every item carries `provenance` (where the underlying data came from)."""
    source = market_source if isinstance(market_source, dict) else {"provider": market_source}
    market_provenance = {k: source.get(k) for k in ("provider", "provider_symbol", "fetched_at", "currency", "adjusted", "value_kind", "stale")}
    anomaly, correlation, risk = assessment["anomaly"], assessment["correlation"], assessment["risk"]
    session_open, session_close = correlation["window"]["session_open"], correlation["window"]["session_close"]
    items: list[dict] = []
    for feature in anomaly["contributing_features"]:
        items.append({"timestamp": session_close, "type": FEATURE_TYPES.get(feature["feature"], "market"), "signal": feature["feature"],
                      "description": feature["explanation"], "value": feature["robust_z"], "source": f"market:{source['provider']}",
                      "provenance": {**market_provenance, "derived": "robust z-score vs the instrument's own behavioural baseline"}})
    for action in assessment.get("corporate_actions", []):
        items.append({"timestamp": session_open, "type": "corporate_action", "signal": action["type"], "description": action["description"], "value": action["factor"],
                      "source": f"market:{source['provider']}", "provenance": {**market_provenance, "treatment": action["treatment"]}})
    scores = anomaly["scores"]
    detector_text = ", ".join(f"{name.replace('_', ' ')} {value:.2f}" for name, value in scores.items() if value is not None)
    items.append({"timestamp": session_close, "type": "anomaly", "signal": "anomaly_ensemble",
                  "description": f"Ensemble anomaly score {anomaly['anomaly_score']:.2f} ({anomaly['severity']}); detectors: {detector_text}; agreement {anomaly['model_agreement']:.2f}.",
                  "value": anomaly["anomaly_score"], "source": "aventra:anomaly_ensemble", "provenance": {**market_provenance, "derived": "heuristic ensemble (not a probability)"}})
    build_up = assessment.get("escalation")
    if build_up and build_up["stage"] in {"building", "alert"}:
        items.append({"timestamp": build_up["started_at"], "type": "escalation", "signal": "temporal_escalation", "description": build_up["explanation"], "value": build_up["level"],
                      "source": "aventra:temporal_escalation", "provenance": {**market_provenance, "derived": "accumulated robust z-scores of the behavioural fingerprint"}})
    for match in correlation.get("matches", []):
        news_provenance = {"publisher": match.get("source"), "url": match.get("url"), "published_at": match["published_at"], "news_id": match["news_id"]}
        items.append({"timestamp": match["published_at"], "type": "news", "signal": "news_article",
                      "description": f"{match['headline']} ({match.get('source') or 'unknown source'}; {session_relation_text(match['hours_from_session'], match['relation'])}; category: {match['category']['category']}).",
                      "value": match["entity"]["confidence"], "source": f"news:{match.get('source') or 'unknown'}", "url": match.get("url"), "provenance": news_provenance})
        if match["sentiment"]:
            s = match["sentiment"]
            items.append({"timestamp": match["published_at"], "type": "sentiment", "signal": "finbert",
                          "description": f"FinBERT classified the headline as {s['label']} (score {s['sentiment_score']:+.2f}, confidence {s['confidence']:.2f}).",
                          "value": s["sentiment_score"], "source": "model:finbert",
                          "provenance": {**news_provenance, "model": s.get("model"), "model_version": s.get("model_version")}})
        items.append({"timestamp": match["published_at"], "type": "correlation", "signal": "cross_source_correlation",
                      "description": f"Temporally associated with the market anomaly: correlation score {match['correlation_score']:.2f} (entity match {match['entity']['method']}).",
                      "value": match["correlation_score"], "source": "aventra:correlation", "provenance": {**news_provenance, "components": match["components"]}})
    agreement = correlation.get("agreement")
    if agreement and agreement["state"] in {"supports", "contradicts", "mixed_news"}:
        items.append({"timestamp": session_close, "type": "correlation", "signal": "cross_source_agreement", "description": agreement["explanation"], "value": agreement["sentiment"],
                      "source": "aventra:agreement", "provenance": {"state": agreement["state"], "articles_scored": agreement["articles_scored"]}})
    nearby = [cp for cp in change_points if cp == assessment["trading_date"]]
    for cp in nearby:
        items.append({"timestamp": session_open, "type": "regime", "signal": "change_point",
                      "description": f"Retrospective change-point analysis (PELT) places a behaviour regime boundary on {cp}. Retrospective context only.",
                      "value": None, "source": "model:ruptures_pelt", "provenance": market_provenance})
    items.append({"timestamp": session_close, "type": "risk", "signal": "risk_score",
                  "description": f"Risk signal {risk['score']:.0f}/100 ({risk['level']}), basis: {risk['basis'].replace('_', ' ')}.",
                  "value": risk["score"], "source": "aventra:risk_model", "provenance": {"method": risk["method"], "components": [c["name"] for c in risk["components"]]}})
    return build_timeline(items)


def build_explanation(assessment: dict, asset_name: str) -> dict:
    anomaly, correlation, risk = assessment["anomaly"], assessment["correlation"], assessment["risk"]
    features = anomaly["contributing_features"]
    matches = correlation.get("matches", [])
    if matches:
        best = matches[0]
        news = f"{len(matches)} article(s) about the asset were published inside the analysis window; the best-aligned was “{best['headline']}”."
        timing = f"The best-aligned article was {session_relation_text(best['hours_from_session'], best['relation'])}."
    elif correlation["status"] == "no_aligned_news":
        news, timing = "No asset-linked news was found inside the analysis window.", "Not applicable."
    else:
        news, timing = "News context unavailable for this assessment.", "Not applicable."
    top = sorted(risk["components"], key=lambda c: c["contribution"], reverse=True)[:3]
    return {
        "what": _what(assessment, asset_name),
        "when": f"Trading session {assessment['trading_date']} ({correlation['window']['session_open']} – {correlation['window']['session_close']} UTC).",
        "how_unusual": f"Ensemble anomaly score {anomaly['anomaly_score']:.2f} ({anomaly['severity']}); fingerprint deviation {assessment['fingerprint_score']:.2f}." if assessment.get("fingerprint_score") is not None else f"Ensemble anomaly score {anomaly['anomaly_score']:.2f} ({anomaly['severity']}).",
        "signals": [f["explanation"] for f in features] or ["No individual dimension exceeded the reporting threshold."],
        "build_up": (assessment.get("escalation") or {}).get("explanation", "Not enough history to assess a build-up over several observations."),
        "news": news,
        "agreement": (correlation.get("agreement") or {}).get("explanation", "Not applicable."),
        "timing": timing,
        "why": f"Risk {risk['score']:.0f}/100 ({risk['level']}); largest contributions: " + ", ".join(f"{c['name']} {c['contribution']:.1f}" for c in top) + ".",
        "caveat": "Signals are temporally aligned; this does not show that any article caused the price movement.",
    }


__all__ = ["build_evidence", "build_explanation", "iso"]
