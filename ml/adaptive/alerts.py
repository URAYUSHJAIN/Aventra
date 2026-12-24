"""Alerts: one per scoring-window day on which at least one rule was triggered, with its attribution and a fixed-template narrative."""
from __future__ import annotations

import pandas as pd

from ml import config
from ml.instruments import ids

LABELS = {
    "fixed_threshold": f"Above the fixed {config.ANOMALY_THRESHOLD:g} threshold",
    "adaptive_limit": "Above the adaptive limit",
    "deviation_consensus": f"At least {config.CONSENSUS_MIN} of 3 deviation metrics beyond their limits",
    "escalation": "Build-up over several observations reached its alert limit",
}


def alert_id(instrument_id: str, date: str) -> str:
    return f"AL-{ids.safe_key(instrument_id)}-{date.replace('-', '')}"


def display_name(instrument: dict) -> str:
    """Short name for sentences: Ethereum (not "Ethereum / USD"), USD/INR for a currency pair, otherwise the full name."""
    name, symbol = instrument["name"], instrument["symbol"]
    if instrument["asset_class"] == "crypto":
        return name.split(" / ")[0]
    if instrument["asset_class"] == "forex" and len(symbol) == 6:
        return f"{symbol[:3]}/{symbol[3:]}"
    return name


def ticker(instrument: dict) -> str:
    """Fund symbols are bare scheme codes, so funds are named instead."""
    return instrument["name"] if instrument["asset_class"] == "mutual_fund" else instrument["symbol"]


def long_date(date: str) -> str:
    ts = pd.Timestamp(date)
    return f"{ts.day} {ts.strftime('%b %Y')}"


def pair(score: float, limit: float) -> tuple[str, str]:
    """Both numbers with as few decimals (2 to 4) as it takes to tell them apart: never "scored 0.45, above its limit of 0.45"."""
    digits = next((d for d in (2, 3) if f"{score:.{d}f}" != f"{limit:.{d}f}"), 4)
    return f"{score:.{digits}f}", f"{limit:.{digits}f}"


def _drivers(attribution: dict) -> str | None:
    top = attribution["contributions"][:2] if attribution["status"] == "ok" else []
    if not top:
        return None
    top = top[:1] if len(top) == 2 and top[1]["percent"] < 10 else top
    what = "the score" if attribution["explains"] == "ensemble_score" else "the distance from normal behaviour"
    names = [f"{c['label'].lower() if k or not c['label'][:1].isdigit() else c['label']} ({c['percent']:.0f} %)" for k, c in enumerate(top)]
    text = " and ".join(names)
    share = sum(c["percent"] for c in top)
    verb = ("explains" if len(top) == 1 else "explain") + (" most of" if share > 50 else " the largest part of")
    return f"{text[0].upper()}{text[1:]} {verb} {what}."


def narrative(instrument: dict, date: str, score: float | None, limit: float | None, triggers: list[dict], attribution: dict, regime: str, build_up: dict | None) -> str:
    names, who, when = {t["name"]: t for t in triggers}, ticker(instrument), long_date(date)
    shown = "no score" if score is None else f"{score:.2f}"
    parts = []
    if "adaptive_limit" in names:
        parts.append("On {} {} scored {}, above its adaptive limit of {}.".format(when, who, *pair(score, limit)))
    elif "fixed_threshold" in names:
        parts.append(f"On {when} {who} scored {shown}, above the fixed threshold of {config.ANOMALY_THRESHOLD:g}" + (f" but below its adaptive limit of {limit:.2f}." if limit is not None else "."))
    if "deviation_consensus" in names:
        count = f"{names['deviation_consensus']['value']:.0f} of 3 deviation metrics were beyond their limits"
        parts.append(f"In addition, {count}." if parts else f"On {when}, {count} for {who}, although its score of {shown} stayed below the limit.")
    if "escalation" in names:
        label = (build_up or {}).get("driver_label") or "unusual behaviour"
        parts.append(f"A build-up of {label} also reached its alert limit." if parts else f"On {when} a build-up of {label} in {who} reached its alert limit; the day's own score was {shown}.")
    drivers = _drivers(attribution)
    if drivers:
        parts.append(drivers)
    if regime != "unknown":
        parts.append(f"The period before it was {regime}.")
    return " ".join(parts)


def build_alert(instrument: dict, day: dict, assessment: dict, attribution: dict, path: list[dict], region: dict | None, event_id: str | None,
                is_current: bool) -> dict:
    """day: date, score, limit, regime, state, triggers (with value and limit), escalation."""
    iid = instrument["instrument_id"]
    risk, anomaly = assessment["risk"], assessment["anomaly"]
    return {
        "alert_id": alert_id(iid, day["date"]), "instrument_id": iid, "symbol": instrument["symbol"], "name": instrument["name"],
        "trading_date": day["date"], "is_current": is_current, "withdrawn": False, "first_seen_at": None, "triggers": day["triggers"],
        "score": day["score"], "severity": anomaly["severity"], "risk": {"score": risk["score"], "level": risk["level"]},
        "regime": day["regime"], "state": day["state"], "attribution": attribution, "path": path, "region": region,
        "narrative": narrative(instrument, day["date"], day["score"], day["limit"], day["triggers"], attribution, day["regime"], day["escalation"]),
        "event_id": event_id, "validated": False,
    }
