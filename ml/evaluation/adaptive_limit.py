"""EXP-08: adaptive limit and deviation metrics against the fixed threshold (experiments/PROTOCOL.md §7).

    py -3.12 -m ml.evaluation.adaptive_limit validation     # scores the validation segment and freezes the settings
    py -3.12 -m ml.evaluation.adaptive_limit test           # refuses to run without the frozen settings; writes the report

Same series, split, seeds and inserted anomalies (scale 1) as EXP-04. The changed rows are recomputed because the stored EXP-04
scores lack the raw return; onsets and component scores are compared with the stored ones and the run stops if they differ.
Limits, ranks and distances come from the production functions of ml/adaptive. Needs the local EXP-04 snapshot and scores, no network.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime, timezone

import numpy as np
import pandas as pd
from scipy.stats import wilcoxon

from ml import config
from ml.adaptive.deviation import deviation_paths
from ml.adaptive.limits import LimitSettings, adaptive_limits, trailing_rank
from ml.adaptive.regime import regime_position
from ml.adaptive.vae import fit_vae
from ml.adaptive.vector import RETURN_SOURCE, build_vector, ewma_standardised
from ml.anomaly.detectors import UnsupervisedDetector
from ml.anomaly.ensemble import combine
from ml.anomaly.statistical import rolling_zscores, statistical_scores
from ml.evaluation import controlled as c4, controlled_report as r4, research_data
from ml.evaluation.synthetic import split_bounds
from ml.features.engineering import compute_features
from ml.features.sets import FEATURE_SETS, select_set
from ml.fingerprint.baseline import compute_fingerprint, deviation_score

logger = logging.getLogger(__name__)
EXPERIMENT_ID = "EXP-08_adaptive_limit"
FROZEN_SETTINGS = config.EXPERIMENT_DIR / "EXP-08_frozen_settings.json"
ALPHAS, GAINS, FLOORS = (0.01, 0.02, 0.03), (0.0, 0.15, 0.30), (0.20, 0.35)
REFERENCE_GAIN = 0.15              # row `adaptive_with_regime` when gain 0 is selected
MAX_FALSE_ALARMS = 0.02
METRICS = ("mahalanobis", "cosine", "vae")
CAPS = {"score": config.LIMIT_CAP, "mahalanobis": np.inf, "cosine": 1.0, "vae": np.inf}
REFERENCES = ("ensemble_default", "lof", "lstm_ae")


# --- scoring ---------------------------------------------------------------------------------------------------------
def ensemble_from_components(statistical_raw: np.ndarray, z: np.ndarray, weights: np.ndarray, forest: np.ndarray) -> np.ndarray:
    """Deployed ensemble score of rows given their z-scores (same rules as compute_fingerprint and statistical_scores)."""
    deviations = deviation_score(z)
    available = ~np.isnan(deviations)
    total = (available * weights).sum(axis=1)
    enough = (available.sum(axis=1) >= max(1, int(np.ceil(z.shape[1] / 2)))) & (total > 0)
    fingerprint = np.where(enough, np.where(available, deviations, 0.0) @ weights / np.where(total > 0, total, 1), np.nan)
    return combine(pd.DataFrame({"statistical": deviation_score(statistical_raw), "fingerprint": fingerprint, "isolation_forest": forest}))["anomaly_score"].to_numpy()


def path_columns(values: dict[str, np.ndarray], volatility: np.ndarray, first: int, alphas) -> pd.DataFrame:
    """Rows from `first` on: value and base quantile (per alpha) of every signal, volatility rank and regime position.
    volatility: 20-day volatility of the same day; like regime_frame, the rank uses the value of the day before."""
    shifted = np.r_[np.nan, volatility[:-1]]
    rank = trailing_rank(shifted, first=first)[first:]
    out = {"rank": rank, "position": np.where(np.isnan(rank), 0.0, regime_position(np.nan_to_num(rank, nan=0.5)))}
    for name, x in values.items():
        out[name] = x[first:]
        for alpha in alphas:
            out[f"q_{name}_{alpha}"] = adaptive_limits(x, settings=LimitSettings(alpha=alpha), first=first)["base_quantile"].to_numpy()[first:]
    return pd.DataFrame(out)


class Scorer:
    """One instrument: models fitted on the clean training segment, and the clean paths that every inserted anomaly continues."""

    def __init__(self, iid: str, asset_class: str, bars: pd.DataFrame, benchmark: pd.DataFrame | None, train_end: int, val_end: int, start: int, alphas):
        self.alphas, self.start = tuple(alphas), start
        self.seconds = {}
        profile = c4.PROFILES[asset_class]
        feature_set = FEATURE_SETS[select_set(profile)]
        feats = compute_features(bars, benchmark, profile)
        fp, meta = compute_fingerprint(feats, feature_set["fingerprint"])
        dims, train = meta["dimensions"], feats.iloc[:train_end]
        forest = UnsupervisedDetector("isolation_forest").fit(train, feature_set["detector"])
        bench_return = (feats["return_1"] - feats["relative_return"]).to_numpy(dtype=float) if benchmark is not None else None
        self.ctx = c4.Context(iid, asset_class, profile, bars, feature_set, feats, fp, dims,
                              {d: c4.guarded_values(feats[d].to_numpy(dtype=float), fp, d) for d in dims}, bench_return, train_end, val_end,
                              float(train["return_1"].std()), {"isolation_forest": forest})
        self.weights = np.array([meta["weights"][d] for d in dims], dtype=float)
        self.score = combine(pd.DataFrame({"statistical": statistical_scores(feats, feature_set["statistical"])["statistical_score"].to_numpy(),
                                           "fingerprint": fp["fingerprint_score"].to_numpy(), "isolation_forest": forest.score(feats)}))["anomaly_score"].to_numpy()

        vectors, vector_meta = build_vector(feats, fp, dims, start)
        self.used, self.excluded, self.complete = vector_meta["dimensions"], vector_meta["excluded_dimensions"], vector_meta["complete"]
        self.u = vectors.to_numpy(dtype=float)
        began = time.perf_counter()
        self.vae = fit_vae(self.u[:train_end][self.complete[:train_end]], self.used)
        self.seconds["vae_fit"] = round(time.perf_counter() - began, 2)
        began = time.perf_counter()
        distance, cosine = deviation_paths(self.u, self.complete, max(0, start - config.ADAPTIVE_WINDOW))
        self.seconds["deviation_paths"] = round(time.perf_counter() - began, 2)
        self.paths = {"score": self.score, "mahalanobis": distance, "cosine": cosine, "vae": self._vae_errors(self.u, self.complete)}
        self.volatility = feats["volatility_20"].to_numpy(dtype=float)

    def _vae_errors(self, u: np.ndarray, complete: np.ndarray) -> np.ndarray:
        out = np.full(len(u), np.nan)
        if complete.any():
            out[complete] = self.vae.errors(u[complete])
        return out

    def clean(self) -> pd.DataFrame:
        return path_columns(self.paths, self.volatility, self.start, self.alphas)

    def event(self, kind: str, t: int) -> pd.DataFrame:
        """Rows [t, end of the anomaly) of a copy with one inserted anomaly; everything before t is the clean path."""
        ctx = self.ctx
        feats = c4.event_features(ctx, c4.apply_pattern(ctx.bars, t, kind, ctx.sigma, 1.0, ctx.profile["has_ohlc"]), t)
        z = c4.event_fingerprint(ctx, feats, t)
        rows = feats.loc[t:]
        statistical = rolling_zscores(feats.loc[t - config.ROLLING_WINDOW - 1:], ctx.feature_set["statistical"]).loc[t:].abs().max(axis=1).to_numpy()
        forest_raw = ctx.detectors["isolation_forest"].raw_scores(rows)
        score = ensemble_from_components(statistical, np.column_stack([z[f"z_{d}"] for d in ctx.dims]), self.weights, ctx.detectors["isolation_forest"].normalizer.transform(forest_raw))
        columns = []
        for d in self.used:
            if d in RETURN_SOURCE:       # the EWMA recursion continues from the clean series
                source = RETURN_SOURCE[d]
                columns.append(ewma_standardised(np.r_[ctx.feats[source].to_numpy(dtype=float)[:t], rows[source].to_numpy(dtype=float)])[t:])
            else:
                columns.append(z[f"z_{d}"])
        changed = np.clip(np.column_stack(columns), -config.VECTOR_CLIP, config.VECTOR_CLIP)
        done = ~np.isnan(changed).any(axis=1)
        distance, cosine = deviation_paths(np.vstack([self.u[:t], changed]), np.r_[self.complete[:t], done], first=t)
        new = {"score": score, "mahalanobis": distance[t:], "cosine": cosine[t:], "vae": self._vae_errors(changed, done)}
        out = path_columns({k: np.r_[self.paths[k][:t], v] for k, v in new.items()}, np.r_[self.volatility[:t], rows["volatility_20"].to_numpy(dtype=float)], t, self.alphas)
        return out.assign(statistical_raw=statistical, isolation_forest_raw=forest_raw, **z)


def check_against_exp04(events: pd.DataFrame, clean_score: np.ndarray, stored: "r4.Instrument") -> None:
    """Same onsets and same component scores as the stored EXP-04 run."""
    old = stored.events[stored.events["scale"] == 1.0]
    same = len(old) == len(events) and all((old[c].to_numpy() == events[c].to_numpy()).all() for c in ("kind", "onset", "offset"))
    if not same:
        raise ValueError(f"{stored.iid}: the inserted anomalies differ from EXP-04")
    for column in ["statistical_raw", "isolation_forest_raw"] + [f"z_{d}" for d in stored.dims]:
        if not np.allclose(old[column].to_numpy(dtype=float), events[column].to_numpy(dtype=float), rtol=1e-5, atol=1e-6, equal_nan=True):
            raise ValueError(f"{stored.iid}: {column} differs from the stored EXP-04 scores")
    for new, reference in ((events["score"], stored.static("ensemble_default", old, {})), (clean_score, stored.static("ensemble_default", stored.clean_rows, {}))):
        new, reference = np.asarray(new, dtype=float), np.asarray(reference, dtype=float)
        both = ~np.isnan(new) & ~np.isnan(reference)
        if not np.allclose(new[both], reference[both], atol=1e-5):
            raise ValueError(f"{stored.iid}: the ensemble score differs from EXP-04")


def score_instrument(iid: str, asset_class: str, index: int, segment: str, alphas=ALPHAS) -> dict:
    began = time.perf_counter()
    bars = research_data.load_bars(iid)
    train_end, val_end = split_bounds(len(bars))
    if segment == "validation":
        bars = bars.iloc[:val_end].reset_index(drop=True)          # test rows are not even loaded into the context
    start, end = (train_end, val_end) if segment == "validation" else (val_end, len(bars))
    benchmark = research_data.load_bars("CRYPTO:CB-BTC-USD") if asset_class == "crypto" and iid != "CRYPTO:CB-BTC-USD" else None
    if benchmark is not None:
        benchmark = benchmark[benchmark["timestamp"] <= bars["timestamp"].iloc[-1]].reset_index(drop=True)
    scorer = Scorer(iid, asset_class, bars, benchmark, train_end, val_end, start, alphas)
    rng = np.random.default_rng(config.RANDOM_SEED * 1000 + index * 10 + (0 if segment == "validation" else 1))      # the EXP-04 seed
    frames, event_id = [], 0
    for kind in c4.types_for(scorer.ctx.profile):
        family, _, days = c4.PATTERNS[kind]
        for t in c4.choose_onsets(rng, start, end, len(days), c4.EVENTS_PER_TYPE):
            frames.append(scorer.event(kind, int(t)).assign(event=event_id, kind=kind, family=family, onset=int(t), offset=np.arange(len(days))))
            event_id += 1
    events, clean = pd.concat(frames, ignore_index=True), scorer.clean()
    check_against_exp04(events, clean["score"].to_numpy(), r4.Instrument.load(iid, segment))
    keep = [c for c in events if not c.startswith("z_") and not c.endswith("_raw")]
    return {"instrument_id": iid, "asset_class": asset_class, "segment": segment, "start": start, "end": end, "train_end": train_end, "alphas": list(alphas),
            "dims": scorer.used, "excluded_dimensions": scorer.excluded, "vae": scorer.vae.metadata(), "clean": clean, "events": events[keep],
            "timings": scorer.seconds, "seconds": round(time.perf_counter() - began, 1)}


# --- decision rules ----------------------------------------------------------------------------------------------------
def limit_of(rows: pd.DataFrame, signal: str, alpha: float, gain: float, floor: float) -> np.ndarray:
    """Vectorised limits.limit_from_quantile."""
    raised = np.nextafter(rows[f"q_{signal}_{alpha}"].to_numpy(dtype=float) * (1 + gain * rows["position"].to_numpy(dtype=float)), np.inf)
    return np.minimum(CAPS[signal], np.maximum(floor, raised))


def reached(values, limit) -> np.ndarray:
    return np.nan_to_num(np.asarray(values, dtype=float), nan=-np.inf) >= np.nan_to_num(np.asarray(limit, dtype=float), nan=np.inf)


def rules(rows: pd.DataFrame, s: dict) -> tuple[dict[str, np.ndarray], dict[str, np.ndarray]]:
    """(alarms, graded score) of every row of the comparison table that needs no stored EXP-04 score."""
    score = rows["score"].to_numpy(dtype=float)
    flags, graded = {"fixed_065": reached(score, np.full(len(score), config.ANOMALY_THRESHOLD))}, {"fixed_065": score}
    gains = {"adaptive_limit": s["gain"], "adaptive_no_regime": 0.0, **({} if s["gain"] else {"adaptive_with_regime": REFERENCE_GAIN})}
    for name, gain in gains.items():
        limit = limit_of(rows, "score", s["alpha"], gain, s["floor"])
        flags[name], graded[name] = reached(score, limit), score / limit
    for name in METRICS:
        limit = limit_of(rows, name, s["alpha"], s["gain"], 0.0)
        flags[name], graded[name] = reached(rows[name], limit), rows[name].to_numpy(dtype=float) / limit
    flags["consensus_2of3"] = np.sum([flags[m] for m in METRICS], axis=0) >= config.CONSENSUS_MIN
    flags["adaptive_or_consensus"] = flags["adaptive_limit"] | flags["consensus_2of3"]
    return flags, {k: np.nan_to_num(v, nan=-1.0) for k, v in graded.items()}


def mean_recall(events: pd.DataFrame, flags: np.ndarray) -> float:
    """Mean over anomaly types of the share of detected events."""
    return float(r4.event_hits(events, flags).groupby("kind")["hit"].mean().mean())


# --- settings (validation only) -------------------------------------------------------------------------------------------
def choose_settings(scored: list[dict]) -> dict:
    table = []
    for alpha in ALPHAS:
        for gain in GAINS:
            for floor in FLOORS:
                recall, alarms = {}, {}
                for item in scored:
                    single = item["events"][item["events"]["family"] == "single_day"]
                    hit, false = (reached(rows["score"], limit_of(rows, "score", alpha, gain, floor)) for rows in (single, item["clean"]))
                    recall.setdefault(item["asset_class"], []).append(mean_recall(single, hit))
                    alarms.setdefault(item["asset_class"], []).append(float(false.mean()))
                recall, alarms = ({k: float(np.mean(v)) for k, v in d.items()} for d in (recall, alarms))
                table.append({"alpha": alpha, "gain": gain, "floor": floor, "recall": recall, "false_alarm_rate": alarms, "mean_recall": float(np.mean(list(recall.values()))),
                              "qualifies": max(alarms.values()) <= MAX_FALSE_ALARMS})
    allowed = [r for r in table if r["qualifies"]]
    if allowed:
        best = min(allowed, key=lambda r: (-round(r["mean_recall"], 9), r["gain"], r["alpha"], -r["floor"]))
    else:
        best = min(table, key=lambda r: (max(r["false_alarm_rate"].values()), r["gain"], r["alpha"], -r["floor"]))
    return {"settings": {k: best[k] for k in ("alpha", "gain", "floor")} | {"cap": config.LIMIT_CAP, "macro_weight": 0.0}, "constraint_met": bool(allowed),
            "validation": {k: best[k] for k in ("recall", "false_alarm_rate", "mean_recall")}, "grid": table}


# --- report ------------------------------------------------------------------------------------------------------------------
def evaluate_instrument(test: dict, stored: "r4.Instrument", validation: "r4.Instrument", settings: dict) -> dict:
    clean, events = test["clean"], test["events"]
    clean_flags, clean_graded = rules(clean, settings)
    event_flags, event_graded = rules(events, settings)
    old = stored.events[stored.events["scale"] == 1.0]
    for name in REFERENCES:
        limit = r4.thresholds([validation.static(name, validation.clean_rows, {})])
        a, b = stored.static(name, stored.clean_rows, {}), stored.static(name, old, {})
        clean_flags[name], event_flags[name] = r4.alarms([a], limit), r4.alarms([b], limit)
        clean_graded[name], event_graded[name] = np.nan_to_num(a, nan=-1.0), np.nan_to_num(b, nan=-1.0)
    single, several = (events["family"] == "single_day").to_numpy(), (events["family"] == "several_days").to_numpy()
    turbulent, onset_turbulent = (clean["rank"] >= config.REGIME_TURBULENT).to_numpy(), (events["rank"] >= config.REGIME_TURBULENT).to_numpy()
    lengths = [len(c4.PATTERNS[k][2]) for k in events.loc[several, "kind"].unique()]
    detectors = {}
    for name, flags in clean_flags.items():
        hits_single, hits_several = (r4.event_hits(events[m], event_flags[name][m]) for m in (single, several))
        both = single & onset_turbulent
        row = {"false_alarm_rate": float(flags.mean()), "false_alarm_rate_turbulent": float(flags[turbulent].mean()) if turbulent.any() else np.nan,
               "single_day_recall": mean_recall(events[single], event_flags[name][single]),
               "single_day_recall_turbulent": mean_recall(events[both], event_flags[name][both]) if both.any() else np.nan,
               "event_recall": float(hits_several.groupby("kind")["hit"].mean().mean()), "event_chance": float(np.mean([r4.chance_level(flags, n) for n in lengths])),
               "delay": float(hits_several["delay"].median()) if hits_several["hit"].any() else np.nan, "pr_auc": np.nan, "recall_at_2pct": np.nan,
               "by_type": {**hits_single.groupby("kind")["hit"].mean().to_dict(), **hits_several.groupby("kind")["hit"].mean().to_dict()}}
        if name in clean_graded:
            a, b = clean_graded[name], event_graded[name][single]
            row["pr_auc"] = r4.single_day_metrics(b, a)["pr_auc"]
            row["recall_at_2pct"] = mean_recall(events[single], r4.alarms([b], r4.thresholds([a])))
        detectors[name] = row
    return {"asset_class": test["asset_class"], "turbulent_days": int(turbulent.sum()), "clean_days": len(clean), "not_scored_days": int(clean["score"].isna().sum()),
            "excluded_dimensions": test["excluded_dimensions"], "timings": test["timings"], "detectors": detectors}


def paired(per_instrument: dict, metric: str, pairs: list[tuple[str, str]]) -> dict:
    """Two-sided Wilcoxon signed-rank tests over instruments, Holm-adjusted over classes and pairs of one table."""
    detail = {}
    for cls in r4.CLASSES:
        rows = [r["detectors"] for r in per_instrument.values() if r["asset_class"] == cls]
        for a, b in pairs:
            d = np.array([r[a][metric] - r[b][metric] for r in rows], dtype=float)
            d = d[~np.isnan(d)]
            detail[f"{cls}|{a}|{b}"] = {"mean_difference": float(d.mean()), "higher_on": int((d > 0).sum()), "lower_on": int((d < 0).sum()), "n": len(d),
                                        "p": 1.0 if np.allclose(d, 0) else float(wilcoxon(d).pvalue)}
    for key, value in r4.holm({k: v["p"] for k, v in detail.items()}).items():
        detail[key]["p_holm"] = value
    return detail


VALUES = ("single_day_recall", "false_alarm_rate", "false_alarm_rate_turbulent", "single_day_recall_turbulent", "pr_auc", "recall_at_2pct", "event_recall", "event_chance", "delay")


def report(frozen: dict) -> dict:
    settings, sample = frozen["settings"], research_data.load_manifest()["sample"]
    per_instrument = {}
    for cls in r4.CLASSES:
        for iid in sample[cls]:
            per_instrument[iid] = evaluate_instrument(pd.read_pickle(score_path(iid, "test")), r4.Instrument.load(iid, "test"), r4.Instrument.load(iid, "validation"), settings)
    rng, summary = np.random.default_rng(config.RANDOM_SEED), {}
    for cls in r4.CLASSES:
        rows = [r for r in per_instrument.values() if r["asset_class"] == cls]
        summary[cls] = {"instruments": len(rows), "with_turbulent_days": sum(r["turbulent_days"] > 0 for r in rows), "turbulent_share_of_days": float(np.mean([r["turbulent_days"] / r["clean_days"] for r in rows])), "detectors": {}}
        for name in rows[0]["detectors"]:
            det = [r["detectors"][name] for r in rows]
            summary[cls]["detectors"][name] = {**{k: r4.interval([d[k] for d in det], rng) for k in VALUES}, "by_type": {k: r4.interval([d["by_type"][k] for d in det], rng) for k in det[0]["by_type"]}}
    regime_row = "adaptive_limit" if settings["gain"] else "adaptive_with_regime"
    against = ["fixed_065", "consensus_2of3", *REFERENCES]
    pairs = [("adaptive_limit", other) for other in against]
    tests = {"H6_single_day_recall": paired(per_instrument, "single_day_recall", pairs), "H6_H7_false_alarm_rate": paired(per_instrument, "false_alarm_rate", pairs),
             "H8_regime_false_alarm_rate_turbulent": paired(per_instrument, "false_alarm_rate_turbulent", [(regime_row, "adaptive_no_regime")]),
             "H8_regime_recall_turbulent": paired(per_instrument, "single_day_recall_turbulent", [(regime_row, "adaptive_no_regime")]),
             "regime_single_day_recall": paired(per_instrument, "single_day_recall", [(regime_row, "adaptive_no_regime")])}
    timings = {k: float(np.median([r["timings"][k] for r in per_instrument.values()])) for k in ("vae_fit", "deviation_paths")}
    return {"experiment_id": EXPERIMENT_ID, "generated_at": now(), "command": "py -3.12 -m ml.evaluation.adaptive_limit test", "protocol": "experiments/PROTOCOL.md §7", "random_seed": config.RANDOM_SEED,
            "frozen_settings_sha256": settings_hash(), "settings": settings, "validation": frozen["validation"], "regime_row": regime_row, "summary": summary, "tests": tests,
            "not_evaluated": {"adaptive_macro": "The ECB stress index is not part of the frozen snapshot and the run used no network; the macro weight stays 0."},
            "median_seconds": timings, "per_instrument": per_instrument, "snapshot": r4.snapshot_summary(),
            "limitations": ["Inserted anomalies are design choices; the results do not measure detection of real events.",
                            "The test segment was already used in EXP-04, and the grid was fixed after a trial on the validation segment.",
                            "Real series contain genuine unusual days that count as false alarms, so false-alarm rates are upper bounds.",
                            "Rows differ in their false-alarm rate, so their recall must be read together with it.",
                            "Only instruments that exist today with a complete five-year history are included (survivorship bias)."]}


def markdown(result: dict) -> str:
    s, ci = result["settings"], r4._ci
    lines = [f"# {result['experiment_id']}", "", f"Generated {result['generated_at']} by `{result['command']}` (seed {result['random_seed']}, frozen settings sha256 `{result['frozen_settings_sha256'][:16]}`). Protocol: {result['protocol']}.", "",
             f"Frozen settings: alpha {s['alpha']}, regime gain {s['gain']}, floor {s['floor']}, cap {s['cap']}, macro weight {s['macro_weight']}. Means over instruments with 95 % bootstrap intervals. Recall and false alarms belong together.", "",
             *[f"Not evaluated: `{k}`. {v}" for k, v in result["not_evaluated"].items()], ""]
    for cls, block in result["summary"].items():
        lines += [f"## {r4.CLASS_LABEL[cls]} ({block['instruments']} instruments)", "",
                  f"{block['turbulent_share_of_days']:.0%} of the clean days are turbulent; {block['with_turbulent_days']} instruments have at least one.", "",
                  "| Row | Recall, single day | False-alarm rate | False alarms, turbulent days | Recall, turbulent days | PR-AUC | Recall at 2 % false alarms |", "|---|---|---|---|---|---|---|"]
        lines += [f"| {n} | {ci(d['single_day_recall'])} | {ci(d['false_alarm_rate'], 4)} | {ci(d['false_alarm_rate_turbulent'], 4)} | {ci(d['single_day_recall_turbulent'])} | {ci(d['pr_auc'])} | {ci(d['recall_at_2pct'])} |"
                  for n, d in block["detectors"].items()]
        lines += ["", "| Row | Event recall, several days | Chance | Delay (days) |", "|---|---|---|---|"]
        lines += [f"| {n} | {ci(d['event_recall'])} | {ci(d['event_chance'])} | {ci(d['delay'], 1)} |" for n, d in block["detectors"].items()]
        kinds = list(block["detectors"]["fixed_065"]["by_type"])
        lines += ["", "Recall by type:", "", "| Row | " + " | ".join(kinds) + " |", "|---|" + "---|" * len(kinds)]
        lines += [f"| {n} | " + " | ".join(ci(d["by_type"][k], 2) for k in kinds) + " |" for n, d in block["detectors"].items()]
        lines.append("")
    for title, tests in result["tests"].items():
        lines += [f"## Tests: {title}", "", "| Class | Row | Against | Mean difference | Higher / lower on | p | p (Holm) |", "|---|---|---|---|---|---|---|"]
        for key, t in tests.items():
            cls, a, b = key.split("|")
            lines.append(f"| {r4.CLASS_LABEL[cls]} | {a} | {b} | {t['mean_difference']:+.4f} | {t['higher_on']} / {t['lower_on']} of {t['n']} | {t['p']:.2g} | {t['p_holm']:.2g} |")
        lines.append("")
    lines += ["## Limitations", ""] + [f"- {item}" for item in result["limitations"]]
    return "\n".join(lines) + "\n"


# --- command line --------------------------------------------------------------------------------------------------------------
def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def score_path(iid: str, segment: str):
    return c4.SCORE_DIR / f"exp08_{segment}__{iid.replace(':', '__')}.pkl"


def settings_hash() -> str:
    if not FROZEN_SETTINGS.exists():
        raise SystemExit(f"{FROZEN_SETTINGS.name} is missing: run the validation stage before the test stage.")
    return hashlib.sha256(FROZEN_SETTINGS.read_bytes()).hexdigest()


def _job(args: tuple) -> tuple[str, float]:
    import torch
    torch.set_num_threads(1)
    iid, asset_class, index, segment, alphas = args
    result = score_instrument(iid, asset_class, index, segment, alphas)
    pd.to_pickle(result, score_path(iid, segment))
    return iid, result["seconds"]


def score_all(segment: str, alphas, workers: int, only: set[str] | None, resume: bool) -> bool:
    sample = research_data.load_manifest()["sample"]
    jobs = [(iid, cls, i, segment, alphas) for i, (iid, cls) in enumerate((iid, cls) for cls, chosen in sample.items() for iid in chosen)]
    jobs = [j for j in jobs if (not only or j[0] in only) and not (resume and score_path(j[0], segment).exists())]
    failures = 0
    with ProcessPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(_job, job): job[0] for job in jobs}
        for done, future in enumerate(as_completed(futures), 1):
            try:
                iid, seconds = future.result()
                logger.info("%d/%d %s in %.1f s", done, len(jobs), iid, seconds)
            except Exception:
                failures += 1
                logger.exception("%s failed", futures[future])
    return failures == 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("stage", choices=("validation", "test"))
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--only", help="Comma-separated instrument IDs: score them, do not freeze or report (debugging)")
    parser.add_argument("--resume", action="store_true", help="Keep instruments that were already scored in this stage")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s", stream=sys.stdout)
    sys.stdout.reconfigure(encoding="utf-8")
    if args.stage == "test":
        logger.info("frozen settings sha256 %s", settings_hash())
        frozen = json.loads(FROZEN_SETTINGS.read_text(encoding="utf-8"))
        alphas = (frozen["settings"]["alpha"],)
    else:
        if FROZEN_SETTINGS.exists() and not args.only:
            raise SystemExit(f"{FROZEN_SETTINGS.name} exists: the settings are frozen.")
        alphas = ALPHAS
    if not score_all(args.stage, alphas, args.workers, set(args.only.split(",")) if args.only else None, args.resume):
        return 1
    if args.only:
        return 0
    if args.stage == "validation":
        sample = research_data.load_manifest()["sample"]
        chosen = choose_settings([pd.read_pickle(score_path(iid, "validation")) for cls in r4.CLASSES for iid in sample[cls]])
        frozen = {"experiment_id": EXPERIMENT_ID, "frozen_at": now(), "stage": "validation segment only; the EXP-08 test stage had not been run",
                  "criterion": "highest mean single-day recall with a mean false-alarm rate of at most 2 % in every class; ties: smaller gain, smaller alpha, higher floor",
                  **chosen, "macro_weight_note": "Weight 0.25 was not tested: the ECB stress index is not in the frozen snapshot and the run used no network.", "snapshot": r4.snapshot_summary()}
        FROZEN_SETTINGS.write_text(json.dumps(frozen, indent=2), encoding="utf-8")
        for row in sorted(frozen["grid"], key=lambda r: -r["mean_recall"]):
            print({k: row[k] for k in ("alpha", "gain", "floor", "qualifies")}, f"{row['mean_recall']:.4f}", {k: round(v, 4) for k, v in row["recall"].items()}, {k: round(v, 4) for k, v in row["false_alarm_rate"].items()})
        print("frozen:", frozen["settings"], "constraint met:", frozen["constraint_met"])
        return 0
    result = report(frozen)
    (config.EXPERIMENT_DIR / f"{EXPERIMENT_ID}.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    (config.EXPERIMENT_DIR / f"{EXPERIMENT_ID}.md").write_text(markdown(result), encoding="utf-8")
    print(markdown(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
