"""Event replay: what the deployed rules said on each observation around the documented events of EXP-05.

    py -3.12 -m ml.evaluation.event_replay            # writes data/reference/event_replays.json (offline; needs the local research snapshot)

Every event uses the setup of EXP-05 (ml/evaluation/known_events.py): history up to one observation after the event, models fitted once on the rows
before the scoring window, no benchmark. The scores, the adaptive limit and the escalation level of a day use that day and earlier rows only. The score
is the deployed default ensemble, so its alarms at 0.65 must equal the `production_default_0.65` record of EXP-05; the script stops if they do not.
Only scores are stored, never prices or returns (provider terms).

Chance level: for each event the share of 30-observation blocks that contain a signal, among the scored observations before the 30 replayed ones.
This is the block rate of EXP-05 (controlled_report.chance_level). The comparison is exploratory: it was not part of the protocol, and blocks overlap.
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from ml import config
from ml.adaptive.layer import score_history
from ml.adaptive.limits import adaptive_limits
from ml.adaptive.regime import regime_frame
from ml.anomaly.ensemble import combine
from ml.anomaly.statistical import statistical_scores
from ml.evaluation import controlled, known_events, research_data
from ml.evaluation.controlled_report import DEFAULT_ENSEMBLE, chance_level, ensemble
from ml.pipelines.intelligence import _scoring_window, escalation_view

logger = logging.getLogger(__name__)
OUTPUT = config.REFERENCE_DIR / "event_replays.json"
EXP05 = config.EXPERIMENT_DIR / f"{known_events.EXPERIMENT_ID}.json"
DETECTOR = "production_default_0.65"      # name of the deployed rule in EXP-05
BEFORE, AFTER = 30, 1                     # observations shown before and after the event observation
RULES = ("fixed_threshold", "adaptive_limit", "escalation")
EVENT_FIELDS = ("id", "group", "instrument_id", "date", "title", "source")
CLASS_OF = {"CRYPTO": "crypto", "FX": "forex", "MF-IN": "mutual_fund"}


def rule_rows(iid: str, asset_class: str, bars: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """Score, adaptive limit, escalation level and the rules reached, for every row; and the first scored row."""
    n = len(bars)
    start = _scoring_window(n)
    ctx = controlled.build_context(iid, asset_class, bars, None, start, n, include_lstm=False)
    detector, dates = ctx.detectors["isolation_forest"], ctx.feats["trading_date"]
    stat = statistical_scores(ctx.feats, ctx.feature_set["statistical"])
    forest = detector.score(ctx.feats)
    forest[:start] = np.nan
    ens = combine(pd.DataFrame({"statistical": stat["statistical_score"], "fingerprint": ctx.fp["fingerprint_score"], "isolation_forest": forest}))
    scores = score_history(ctx.feats, ctx.fp, stat, ens, detector, start)
    if not np.allclose(scores[start:], ensemble(controlled.clean_scores(ctx, start, n).iloc[start:n], ctx.dims, DEFAULT_ENSEMBLE), atol=1e-9, equal_nan=True):
        raise RuntimeError(f"{iid}: the score differs from the ensemble evaluated in EXP-05")
    limit = adaptive_limits(scores, regime_frame(ctx.feats)["position"], first=start)["limit"].to_numpy()
    _, views = escalation_view(ctx.fp, start, dates)
    level = np.array([np.nan if v is None or v["level"] is None else v["level"] for v in views])
    rows = pd.DataFrame({"date": dates.dt.strftime("%Y-%m-%d"), "score": scores, "adaptive_limit": limit, "escalation": level})
    rows["fixed_threshold"] = np.nan_to_num(scores, nan=-np.inf) >= config.ANOMALY_THRESHOLD
    rows["over_adaptive"] = np.nan_to_num(scores, nan=-np.inf) >= np.nan_to_num(limit, nan=np.inf)
    rows["over_escalation"] = np.nan_to_num(level, nan=-np.inf) >= 1
    return rows, start


def replay_event(event: dict) -> dict:
    iid = event["instrument_id"]
    out = {k: event[k] for k in EVENT_FIELDS} | {"asset_class": CLASS_OF[iid.split(":")[0]]}
    try:
        bars = research_data.load_bars(iid, study_window=False)      # a changed snapshot raises ValueError and stops the script
    except (FileNotFoundError, KeyError):
        return {**out, "status": "unavailable", "reason": "This instrument is not in the frozen research data."}
    try:
        bars, at = known_events.as_of_rows(bars, event["date"])
        rows, start = rule_rows(iid, out["asset_class"], bars)
    except ValueError:
        return {**out, "status": "unavailable", "reason": "The frozen research data has too little history for this event."}
    first = at - BEFORE
    if first < start or rows["adaptive_limit"].iloc[first:at + 1].isna().any() or rows["escalation"].iloc[first:at + 1].isna().any():
        return {**out, "status": "unavailable", "reason": f"The frozen research data has too little history for {BEFORE} scored observations before this event."}
    flags = {"fixed_threshold": rows["fixed_threshold"].to_numpy(), "adaptive_limit": rows["over_adaptive"].to_numpy(), "escalation": rows["over_escalation"].to_numpy()}
    flags["any"] = np.any(list(flags.values()), axis=0)
    chance = {name: chance_level(f[start:first], BEFORE) for name, f in flags.items()}
    days = [{"date": r.date, "offset": i - at, "score": _num(r.score), "adaptive_limit": _num(r.adaptive_limit), "escalation": _num(r.escalation), "signals": [n for n in RULES if flags[n][i]]}
            for i, r in zip(range(first, len(rows)), rows.iloc[first:].itertuples())]
    before = {name: np.flatnonzero(f[first:at]) for name, f in flags.items()}
    return {**out, "status": "ok", "reason": None, "observation": rows["date"].iloc[at],
            "before": {name: {"days": len(hit), "first_offset": int(hit[0]) - BEFORE if len(hit) else None} for name, hit in before.items()},
            "chance": {name: None if np.isnan(c) else round(c, 4) for name, c in chance.items()}, "chance_rows": first - start, "days": days}


def _num(value, digits: int = 4):
    return None if value is None or np.isnan(value) else round(float(value), digits)


def fixed_outcome(replay: dict) -> dict:
    """Hit, delay and early alarm of the fixed limit as EXP-05 defines them, read from the stored days."""
    flag = {d["offset"]: "fixed_threshold" in d["signals"] for d in replay["days"]}
    hits = [k for k in range(known_events.WINDOW) if flag.get(k)]
    return {"hit": bool(hits), "delay": hits[0] if hits else None, "early": any(flag[-k] for k in range(1, known_events.GAP + 1))}


def summarise(replays: list[dict]) -> dict:
    ready = [r for r in replays if r["status"] == "ok"]
    rules = {}
    for name in (*RULES, "any"):
        count = sum(r["before"][name]["days"] > 0 for r in ready)
        known = [r["chance"][name] for r in ready if r["chance"][name] is not None]
        complete = bool(ready) and len(known) == len(ready)
        on_event = sum(bool(day["signals"]) if name == "any" else name in day["signals"] for r in ready for day in r["days"] if day["offset"] == 0)
        rules[name] = {"events_with_signal_before": count, "events_with_signal_on_the_day": on_event, "expected_by_chance": round(sum(known), 1) if complete else None,
                       "p_at_least": round(known_events.at_least(known, count), 3) if complete else None}
    return {"events": len(replays), "available": len(ready), "rules": rules}


def overlapping(events: list[dict], replays: list[dict]) -> int:
    """Replays whose observations before the event include another documented event of the same instrument."""
    dates = {e["id"]: (e["instrument_id"], e["date"]) for e in events}
    return sum(any(i != r["id"] and iid == r["instrument_id"] and r["days"][0]["date"] <= date < r["observation"] for i, (iid, date) in dates.items()) for r in replays if r["status"] == "ok")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    sys.stdout.reconfigure(encoding="utf-8")
    events = json.loads(known_events.EVENTS_FILE.read_text(encoding="utf-8"))["events"]
    recorded = {e["id"]: e["detectors"][DETECTOR] for e in json.loads(EXP05.read_text(encoding="utf-8"))["events"]}
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        replays = list(pool.map(replay_event, events))
    for r in replays:
        if r["status"] == "ok" and fixed_outcome(r) != {k: recorded[r["id"]][k] for k in ("hit", "delay", "early")}:
            raise SystemExit(f"{r['id']}: {fixed_outcome(r)} does not agree with EXP-05 {recorded[r['id']]}")
    names = {i: m["name"] for i, m in research_data.load_manifest()["instruments"].items()}
    result = {"generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "command": "py -3.12 -m ml.evaluation.event_replay", "events_file": "data/reference/known_events.json",
              "agrees_with": {"experiment": known_events.EXPERIMENT_ID, "detector": DETECTOR}, "random_seed": config.RANDOM_SEED, "fixed_limit": config.ANOMALY_THRESHOLD, "escalation_limit": 1.0,
              "observations_before": BEFORE, "observations_after": AFTER, "summary": summarise(replays),
              "chance_method": f"For each event: the share of {BEFORE}-observation blocks that contain a signal, among the scored observations before the {BEFORE} replayed ones. Exploratory, not part of the protocol.",
              "limitations": [f"The events are not a random sample, and {len(events)} are few.", f"In {overlapping(events, replays)} replays the observations before the event include another documented event of the same instrument.", "Some events are documented because the market moved on that day.",
                              "Models are fitted once, before the scoring window of the event, as in EXP-05. The return against a benchmark is not used.",
                              "Daily data: a signal is known only after the day has ended."],
              "events": [{**r, "instrument_name": names.get(r["instrument_id"], r["instrument_id"])} for r in replays]}
    OUTPUT.write_text(json.dumps(result, ensure_ascii=False, allow_nan=False, separators=(",", ":")).replace('{"id"', '\n{"id"') + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(result["summary"], indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
