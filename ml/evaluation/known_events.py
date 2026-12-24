"""EXP-05: documented real events (experiments/PROTOCOL.md §3).

    py -3.12 -m ml.evaluation.known_events

For every event in data/reference/known_events.json the detectors are run as of that date: up to five years of history,
models fitted only on rows before the last 250 observations, class weights and escalation settings from EXP-04 (chosen on
validation data). Alarm thresholds come from the observations before the event. A hit is an alarm on the first observation on
or after the event date or on the next one. Each event's own alarm rate before the event gives the chance of a hit.
"""
from __future__ import annotations

import json
import logging
import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from ml import config
from ml.evaluation import controlled, research_data
from ml.evaluation.controlled import FROZEN_SETTINGS, frozen_settings_hash
from ml.evaluation.controlled_report import BUDGET, DEFAULT_ENSEMBLE, DETECTORS, Instrument, alarms, chance_level, ensemble, thresholds
from ml.pipelines.intelligence import _scoring_window

logger = logging.getLogger(__name__)
EXPERIMENT_ID = "EXP-05_documented_events"
EVENTS_FILE = config.REFERENCE_DIR / "known_events.json"
GAP = 5              # observations directly before the event that are left out of the threshold window
WINDOW = 2           # event observation and the next one
HISTORY_YEARS = 5
GROUPS = ("census", "act", "shock")


def as_of_rows(bars: pd.DataFrame, date: str) -> tuple[pd.DataFrame, int]:
    """History available one observation after the event, and the row of the first observation on or after the event date."""
    day = pd.Timestamp(date, tz="UTC")
    local = bars["timestamp"] + pd.Timedelta(hours=12)             # session opens are stamped in UTC; noon avoids a date shift for Indian sessions
    position = int((local.dt.normalize() >= day).to_numpy().argmax())
    if local.iloc[position].normalize() < day:
        raise ValueError(f"no observation on or after {date}")
    last = min(position + WINDOW, len(bars))
    first = int((bars["timestamp"] >= day - pd.DateOffset(years=HISTORY_YEARS)).to_numpy().argmax())
    return bars.iloc[first:last].reset_index(drop=True), position - first


def score_event(event: dict, settings: dict, include_lstm: bool = True) -> dict:
    iid = event["instrument_id"]
    asset_class = {"CRYPTO": "crypto", "FX": "forex", "MF-IN": "mutual_fund"}[iid.split(":")[0]]
    bars, at = as_of_rows(research_data.load_bars(iid, study_window=False), event["date"])
    n = len(bars)
    start = _scoring_window(n)
    ctx = controlled.build_context(iid, asset_class, bars, None, start, n, include_lstm)
    ins = Instrument({"instrument_id": iid, "asset_class": asset_class, "dims": ctx.dims, "clean": controlled.clean_scores(ctx, start, n), "events": pd.DataFrame(),
                      "start": start, "end": n, "train_end": start})
    event_row, before = at - start, at - start - GAP
    out = {**event, "observation": str(ctx.feats["trading_date"].iloc[at].date()), "history_rows": n, "threshold_rows": before,
           "return": round(float(ctx.feats["return_1"].iloc[at]), 5), "next_return": round(float(ctx.feats["return_1"].iloc[at + 1]), 5) if at + 1 < n else None, "detectors": {}}
    rules = {name: ins.channel_scores(name, settings, None) for name in DETECTORS if include_lstm or name != "lstm_ae"}
    for name, scores in rules.items():
        flags = alarms(scores, thresholds([s[:before] for s in scores]))
        out["detectors"][name] = _outcome(flags, event_row, before)
    production = ensemble(ins.clean_rows, ctx.dims, DEFAULT_ENSEMBLE) >= config.ANOMALY_THRESHOLD
    out["detectors"]["production_default_0.65"] = _outcome(production, event_row, before)
    return out


def _outcome(flags: np.ndarray, at: int, before: int) -> dict:
    window = np.flatnonzero(flags[at:at + WINDOW])
    return {"hit": bool(len(window)), "delay": int(window[0]) if len(window) else None, "chance": chance_level(flags[:before], WINDOW), "alarm_rate": float(flags[:before].mean()),
            "early": bool(flags[at - GAP:at].any()), "early_chance": chance_level(flags[:before], GAP)}


def at_least(probabilities: list[float], hits: int) -> float:
    """P(number of chance hits >= hits) for independent events with their own probabilities (Poisson-binomial)."""
    distribution = np.array([1.0])
    for p in probabilities:
        distribution = np.convolve(distribution, [1 - p, p])
    return float(min(1.0, distribution[hits:].sum()))


def summarise(results: list[dict]) -> dict:
    summary = {}
    for group in (*GROUPS, "all"):
        rows = [r for r in results if group in (r["group"], "all")]
        summary[group] = {"events": len(rows), "detectors": {}}
        for name in rows[0]["detectors"]:
            d = [r["detectors"][name] for r in rows]
            hits, early = sum(x["hit"] for x in d), sum(x["early"] for x in d)
            summary[group]["detectors"][name] = {"hits": hits, "expected_by_chance": round(sum(x["chance"] for x in d), 2), "p": at_least([x["chance"] for x in d], hits),
                                                 "early_alarms": early, "early_expected": round(sum(x["early_chance"] for x in d), 2), "early_p": at_least([x["early_chance"] for x in d], early),
                                                 "mean_alarm_rate_before": float(np.mean([x["alarm_rate"] for x in d]))}
    return summary


def markdown(result: dict) -> str:
    lines = [f"# {result['experiment_id']}", "", f"Generated {result['generated_at']} by `{result['command']}` (frozen EXP-04 settings sha256 `{result['frozen_settings_sha256'][:16]}`). Protocol: {result['protocol']}.", "",
             "Hits are alarms on the event observation or the next one at a 2 % alarm budget per instrument. `Chance` is the number of hits expected from each detector's own alarm rate before the event.", ""]
    for group, block in result["summary"].items():
        lines += [f"## {group} ({block['events']} events)", "", "| Detector | Hits | Chance | p | Alarm in the 5 observations before | Chance | p | Alarm rate before |", "|---|---|---|---|---|---|---|---|"]
        lines += [f"| {name} | {d['hits']} / {block['events']} | {d['expected_by_chance']:.1f} | {d['p']:.2g} | {d['early_alarms']} / {block['events']} | {d['early_expected']:.1f} | {d['early_p']:.2g} | {d['mean_alarm_rate_before']:.3f} |" for name, d in block["detectors"].items()]
        lines.append("")
    names = ["ensemble_default", "ensemble_calibrated", "escalation", "two_channel"]
    lines += ["## Events", "", "| Date | Instrument | Event | Return | Next | " + " | ".join(names) + " |", "|---|---|---|---|---|" + "---|" * len(names)]
    for r in result["events"]:
        following = "n/a" if r["next_return"] is None else f"{r['next_return']:+.2%}"
        lines.append(f"| {r['date']} | {r['instrument_id']} | [{r['title']}]({r['source']}) | {r['return']:+.2%} | {following} | " + " | ".join("hit" if r["detectors"][n]["hit"] else "–" for n in names) + " |")
    return "\n".join(lines + ["", "## Limitations", ""] + [f"- {x}" for x in result["limitations"]]) + "\n"


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    sys.stdout.reconfigure(encoding="utf-8")
    digest, settings = frozen_settings_hash(), json.loads(FROZEN_SETTINGS.read_text(encoding="utf-8"))
    events = json.loads(EVENTS_FILE.read_text(encoding="utf-8"))["events"]
    with ProcessPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(score_event, events, [settings] * len(events)))
    result = {"experiment_id": EXPERIMENT_ID, "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "command": "py -3.12 -m ml.evaluation.known_events", "protocol": "experiments/PROTOCOL.md §3",
              "frozen_settings_sha256": digest, "budget": BUDGET, "summary": summarise(results), "events": results,
              "limitations": ["Events other than the intervention census were chosen by the authors from public records; they are not a random sample.",
                              "Market-shock days are documented because the market moved, so detecting them is easier by construction.",
                              "Daily data: an alarm is available only after the day's close. Detection is not prediction.",
                              "41 events are few; events on the same instrument are treated as independent in the test."]}
    (config.EXPERIMENT_DIR / f"{EXPERIMENT_ID}.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    text = markdown(result)
    (config.EXPERIMENT_DIR / f"{EXPERIMENT_ID}.md").write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
