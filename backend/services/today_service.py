"""Newest stored analysis of every analysed instrument: the ranking of /today and the comparison with other assets of the same class.

Reads stored runs only and never starts an analysis. Runs are immutable and large, so the few values needed here are selected inside the database
and kept per run in this process.
"""
from __future__ import annotations

from datetime import datetime
from threading import Lock

from sqlalchemy import and_, func, select

from ml import config
from ml.adaptive.alerts import display_name
from ml.data import db, store
from ml.data.calendars import missed_sessions
from ml.instruments import ids

UNUSUAL_TRIGGERS = {"adaptive_limit", "deviation_consensus"}      # the "unusual" verdicts of ml/adaptive/layer.day_state; the fixed limit alone or a build-up is not one
CLASS_NOUN = {"crypto": "crypto assets", "forex": "currency pairs", "mutual_fund": "funds", "equity": "shares", "etf": "ETFs", "reit": "REITs", "invit": "InvITs",
              "bond": "bonds", "index": "indices", "rate": "interest-rate series", "commodity": "commodities"}
RANKING = "Score divided by the asset's own adaptive limit, on its last observation. 1.00 or more means at or above that limit. Not a probability and not validated."
UNUSUAL = "Unusual: the day's score reached the asset's adaptive limit, or at least two deviation metrics were beyond theirs."
_runs: dict[str, dict] = {}
_lock = Lock()


# --- stored runs -------------------------------------------------------------------------------------------------------------
def _newest_run_ids() -> list[str]:
    r = db.analysis_runs
    newest = select(r.c.instrument_id, func.max(r.c.created_at).label("at")).group_by(r.c.instrument_id)
    if not config.synthetic_test_data_enabled():
        newest = newest.where(r.c.instrument_id.notlike("TEST:%"))
    newest = newest.subquery()
    stmt = select(func.max(r.c.run_id)).join(newest, and_(r.c.instrument_id == newest.c.instrument_id, r.c.created_at == newest.c.at)).group_by(r.c.instrument_id)
    with db.get_engine().connect() as conn:
        return list(conn.execute(stmt).scalars())


def _load(run_ids: list[str]) -> dict[str, dict]:
    r = db.analysis_runs
    part = {"asset": ("asset",), "latest": ("market", "latest"), "adaptive_status": ("adaptive", "status"), "adaptive_reason": ("adaptive", "reason"), "current": ("adaptive", "current"),
            "verdict": ("adaptive", "verdict"), "series": ("adaptive", "series"), "anomaly": ("current_assessment", "anomaly"), "attribution": ("current_assessment", "attribution")}
    stmt = select(r.c.run_id, r.c.instrument_id, r.c.created_at, *(r.c.result[path].label(name) for name, path in part.items())).where(r.c.run_id.in_(run_ids))
    with db.get_engine().connect() as conn:
        return {row["run_id"]: _compact(row) for row in conn.execute(stmt).mappings()}


def newest_runs() -> list[dict]:
    run_ids = _newest_run_ids()
    with _lock:
        missing = [i for i in run_ids if i not in _runs]
        for at in range(0, len(missing), 50):
            _runs.update(_load(missing[at:at + 50]))
        for old in _runs.keys() - set(run_ids):
            del _runs[old]
        return [_runs[i] for i in run_ids if i in _runs]


def _compact(row) -> dict:
    asset, current, anomaly = row["asset"], row["current"] or {}, row["anomaly"] or {}
    status, scored = row["adaptive_status"], anomaly.get("score_status") != "not_scored"
    limit = current.get("limit") if status == "ok" else None
    score = current.get("score") if status == "ok" else anomaly.get("anomaly_score") if scored else None
    fixed = current.get("fixed_limit") or config.ANOMALY_THRESHOLD
    triggers = current.get("triggers") if status == "ok" else ["fixed_threshold"] if anomaly.get("is_anomaly") else []
    # A limit is at least LIMIT_FLOOR, so the division is safe.
    ratio = round(score / limit, 4) if score is not None and limit else None
    return {
        "row": {"instrument_id": row["instrument_id"], "symbol": asset["symbol"], "name": asset["name"], "short_name": display_name(asset), "asset_class": asset["asset_class"],
                "exchange": asset.get("exchange"), "date": (row["latest"] or {}).get("trading_date"), "in_progress": bool(current.get("in_progress")), "score": score, "fixed_limit": fixed,
                "adaptive_limit": limit, "ratio": ratio, "unusual": bool(UNUSUAL_TRIGGERS & set(triggers or [])), "state": (row["verdict"] or {}).get("state"), "triggers": triggers or [],
                "driver": _driver(row["attribution"], anomaly), "no_limit_reason": None if ratio is not None else _no_limit_reason(status, row["adaptive_reason"]),
                "analysed_at": store.iso(row["created_at"])},
        "calendar": asset.get("calendar"),
        "days": {d["date"]: bool(UNUSUAL_TRIGGERS & set(d["triggers"])) for d in row["series"] or [] if d.get("score") is not None and d.get("limit") is not None} if status == "ok" else {},
    }


def _driver(attribution: dict | None, anomaly: dict) -> dict | None:
    """The largest signal that raised the score, or else the largest deviation of the day."""
    if attribution and attribution.get("status") == "ok":
        top = next((c for c in attribution["contributions"] if c["effect"] == "raises"), None)
        if top:
            return {"label": top["label"], "percent": top["percent"], "source": "attribution"}
    top = next(iter(anomaly.get("contributing_features") or []), None)
    return {"label": top["label"], "percent": None, "source": "deviation"} if top else None


def _no_limit_reason(status: str | None, reason: str | None) -> str:
    if status is None:
        return "This analysis was stored before adaptive limits existed. Analyse the asset again to rank it."
    if status == "insufficient_history":
        return reason or "Not enough earlier days for an adaptive limit."
    return "The latest day could not be scored." if status == "ok" else "The adaptive limit could not be calculated in this analysis."


def _freshness(run: dict, now: datetime) -> dict:
    row = run["row"]
    if not row["date"]:
        return {"status": "unknown", "missed_sessions": None, "expected_date": None}
    delay = config.TODAY_PUBLISH_HOURS.get(row["asset_class"], config.TODAY_PUBLISH_HOURS_DEFAULT)
    missed, expected = missed_sessions(row["date"], run["calendar"], delay, now)
    return {"status": "older" if missed else "current", "missed_sessions": missed, "expected_date": expected}


# --- /api/today --------------------------------------------------------------------------------------------------------------
def today(now: datetime | None = None) -> dict:
    now = now or store.now_utc()
    rows = [{**run["row"], "freshness": _freshness(run, now)} for run in newest_runs()]
    order = lambda r: (r["freshness"]["status"] != "current", -(r["ratio"] or 0), -(r["score"] or 0), r["name"], r["instrument_id"])      # noqa: E731
    rows.sort(key=order)
    return {"generated_at": store.iso(now), "analysed": len(rows), "ranked": [r for r in rows if r["ratio"] is not None], "without_limit": [r for r in rows if r["ratio"] is None],
            "method": {"ranking": RANKING, "unusual": UNUSUAL, "validated": False}}


# --- asset or market? --------------------------------------------------------------------------------------------------------
def asset_key(row: dict, isin: str | None = None) -> str:
    """What counts as one asset: the coin of a crypto pair, a currency pair in either direction, the ISIN of a security, otherwise the instrument itself."""
    iid = row["instrument_id"]
    if row["asset_class"] == "crypto" and iid.startswith("CRYPTO:"):
        return f"coin:{row['symbol'].upper() if iid.startswith('CRYPTO:CG-') else ids.crypto_base(iid)}"      # CoinGecko ids carry the coin's name; its ticker is the symbol
    if row["asset_class"] == "forex" and len(row["symbol"]) == 6:
        return "pair:" + "".join(sorted((row["symbol"][:3], row["symbol"][3:])))
    return f"isin:{isin}" if isin else iid


def peers(instrument_id: str, day: str | None = None) -> dict:
    runs = {run["row"]["instrument_id"]: run for run in newest_runs()}
    limits = {"min_assets": config.PEER_MIN_ASSETS, "wide_min": config.PEER_WIDE_MIN, "wide_share": config.PEER_WIDE_SHARE, "validated": False}
    own = runs.get(instrument_id)
    base = {"instrument_id": instrument_id, "day": day or (own["row"]["date"] if own else None), "asset_class": own["row"]["asset_class"] if own else None,
            "compared": 0, "unusual": 0, "asset_unusual": None, "wider_move_possible": False, "limits": limits, "definition": UNUSUAL}
    if own is None:
        return {**base, "status": "not_analysed", "sentence": "This asset has no stored analysis to compare."}
    day, name = base["day"], own["row"]["short_name"]
    if day not in own["days"]:
        return {**base, "status": "no_data", "sentence": f"{name} has no adaptive result for this day, so it is not compared with other assets."}
    same_class = [r for r in runs.values() if r["row"]["asset_class"] == base["asset_class"] and day in r["days"]]
    isins = {i: row.get("isin") for i, row in store.instruments_by_ids([r["row"]["instrument_id"] for r in same_class]).items()}
    # One result per asset: that of the requested listing for its own asset, otherwise the most recently analysed listing.
    chosen: dict[str, bool] = {}
    for run in sorted(same_class, key=lambda r: (r is own, r["row"]["analysed_at"], r["row"]["instrument_id"])):
        chosen[asset_key(run["row"], isins.get(run["row"]["instrument_id"]))] = run["days"][day]
    total, unusual, mine = len(chosen), sum(chosen.values()), own["days"][day]
    base.update(compared=total, unusual=unusual, asset_unusual=mine)
    if total < config.PEER_MIN_ASSETS:
        return {**base, "status": "not_enough_assets", "sentence": "Not enough analysed assets to compare."}
    wide = unusual >= config.PEER_WIDE_MIN and unusual / total >= config.PEER_WIDE_SHARE
    return {**base, "status": "ok", "wider_move_possible": wide, "sentence": _sentence(name, CLASS_NOUN.get(base["asset_class"], "assets"), total, unusual, mine, wide)}


def _sentence(name: str, noun: str, total: int, unusual: int, mine: bool, wide: bool) -> str:
    if not unusual:
        return f"None of {total} analysed {noun} was unusual on this day."
    if mine and unusual == 1:
        return f"Only {name} was unusual among {total} analysed {noun}."
    count = f"{unusual} of {total} analysed {noun} {'was' if unusual == 1 else 'were'} unusual on this day"
    if not mine:
        return f"{count}, but not {name}."
    return f"{count}, so this may be a wider move." if wide else f"{count}."
