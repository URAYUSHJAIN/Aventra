"""EXP-04: calibration on validation scores and the final test report (experiments/PROTOCOL.md §2).

    py -3.12 -m ml.evaluation.controlled_report calibrate     # validation only → experiments/results/EXP-04_frozen_settings.json
    py -3.12 -m ml.evaluation.controlled_report test          # needs the frozen settings and the scored test segment
"""
from __future__ import annotations

import argparse
import itertools
import json
import sys
from datetime import datetime, timezone

import numpy as np
import pandas as pd
from scipy.stats import wilcoxon
from sklearn.metrics import roc_auc_score

from ml import config
from ml.evaluation import research_data
from ml.evaluation.controlled import FROZEN_SETTINGS, PATTERNS, SCALES, SIGNAL_GROUP, frozen_settings_hash, score_path
from ml.evaluation.synthetic import split_bounds
from ml.fingerprint.baseline import deviation_score
from ml.temporal.escalation import CHANNELS, EscalationMonitor, alarm_threshold, available_channels, channel_matrix, onset_position

EXPERIMENT_ID = "EXP-04_controlled_anomalies"
BUDGET = 0.02
NOMINAL_POSITIVES, NOMINAL_NEGATIVES = 10, 274
COMPONENTS = ("statistical", "fingerprint", "isolation_forest", "lof")
AGGREGATORS = ("mean", "top2", "max")
DEFAULT_ENSEMBLE = {"weights": {"statistical": 0.35, "fingerprint": 0.35, "isolation_forest": 0.30, "lof": 0.0}, "aggregator": "mean"}
CLASSES = ("crypto", "forex", "mutual_fund")
CLASS_LABEL = {"crypto": "Crypto", "forex": "Forex", "mutual_fund": "Mutual funds"}
DETECTORS = ("statistical", "isolation_forest", "lof", "lstm_ae", "fingerprint", "ensemble_default", "ensemble_calibrated", "cusum_rolling_z", "escalation",
             "two_channel_rolling_z", "two_channel")
BOOTSTRAP = 10_000
PRICE_CHANNELS = ["price_up", "price_down", "price_swings"]
DESIGN_GRID = [dict(method=m, k=k, clip=clip, cap=cap, channels=ch)
               for m, k, cap in [("cusum", k, cap) for k in (0.25, 0.5, 0.75, 1.0) for cap in (6.0, 10.0, 1e9)] + [("ewma", k, 1e9) for k in (0.15, 0.2, 0.3, 0.4)]
               for clip in (2.0, 3.0, 4.0) for ch in (None, [c for c in CHANNELS if not c.startswith("relative")])]


# --- scores ------------------------------------------------------------------------------------------
def aggregate(deviations: np.ndarray, how: str) -> np.ndarray:
    """Fingerprint score from the per-dimension deviation scores (mean = production)."""
    if how == "mean":
        return np.nanmean(deviations, axis=1)
    ordered = -np.sort(-np.where(np.isnan(deviations), 0.0, deviations), axis=1)
    return ordered[:, 0] if how == "max" else ordered[:, :2].mean(axis=1)


def components(rows: pd.DataFrame, dims: list[str], aggregator: str) -> np.ndarray:
    deviations = deviation_score(rows[[f"z_{d}" for d in dims]].to_numpy(dtype=float))
    return np.column_stack([deviation_score(rows["statistical_raw"].to_numpy(dtype=float)), aggregate(deviations, aggregator), rows["isolation_forest_norm"], rows["lof_norm"]])


def ensemble(rows: pd.DataFrame, dims: list[str], settings: dict) -> np.ndarray:
    w = np.array([settings["weights"][c] for c in COMPONENTS])
    return components(rows, dims, settings["aggregator"]) @ w / w.sum()


def average_precision(scores: np.ndarray, positive: np.ndarray, weights: np.ndarray) -> float:
    """Weighted average precision with ties handled like scikit-learn."""
    order = np.argsort(-scores, kind="stable")
    s, tp, fp = scores[order], np.cumsum(weights[order] * positive[order]), np.cumsum(weights[order] * ~positive[order])
    last = np.r_[s[1:] != s[:-1], True]
    precision, recall = tp[last] / (tp[last] + fp[last]), tp[last] / tp[-1]
    return float(np.sum(np.diff(np.r_[0.0, recall]) * precision))


def single_day_metrics(event_scores: np.ndarray, clean_scores: np.ndarray) -> dict:
    s, y = np.r_[event_scores, clean_scores], np.r_[np.ones(len(event_scores), bool), np.zeros(len(clean_scores), bool)]
    w = np.where(y, NOMINAL_POSITIVES / NOMINAL_NEGATIVES * len(clean_scores) / len(event_scores), 1.0)
    return {"pr_auc": average_precision(s, y, w), "roc_auc": float(roc_auc_score(y, s))}


class Instrument:
    """Cached scores of one instrument and the daily alarm statistics derived from them."""

    def __init__(self, raw: dict):
        self.raw = raw
        self.iid, self.asset_class, self.dims = raw["instrument_id"], raw["asset_class"], raw["dims"]
        self.clean, self.events = self.raw["clean"], self.raw["events"]
        self.start, self.end, self.train_end = self.raw["start"], self.raw["end"], self.raw["train_end"]
        self.clean_rows = self.clean.iloc[self.start:self.end]
        self._cusum: dict = {}

    @classmethod
    def load(cls, iid: str, segment: str) -> "Instrument":
        return cls(pd.read_pickle(score_path(iid, segment)))

    def family(self, family: str, scale: float = 1.0) -> pd.DataFrame:
        return self.events[(self.events["family"] == family) & (self.events["scale"] == scale)]

    def static(self, name: str, rows: pd.DataFrame, settings: dict) -> np.ndarray:
        if name == "ensemble_default":
            return ensemble(rows, self.dims, DEFAULT_ENSEMBLE)
        if name == "ensemble_calibrated":
            return ensemble(rows, self.dims, settings["ensemble"][self.asset_class])
        if name == "fingerprint":
            return aggregate(deviation_score(rows[[f"z_{d}" for d in self.dims]].to_numpy(dtype=float)), "mean")
        return rows[f"{name}_raw"].to_numpy(dtype=float)

    def monitor(self, design: dict, prefix: str) -> tuple[EscalationMonitor, np.ndarray]:
        """Monitor fitted on the clean training segment, and its path over the clean series."""
        key = (json.dumps(design, sort_keys=True), prefix)
        if key not in self._cusum:
            allowed = design["channels"] or list(CHANNELS)
            fitted = EscalationMonitor(k=design["k"], clip=design["clip"], cap=design["cap"], method=design["method"], prefix=prefix,
                                       channels=available_channels(self.clean, allowed, prefix)).fit(self.clean.iloc[:self.train_end])
            self._cusum[key] = (fitted, fitted.path(self.clean))
        return self._cusum[key]

    def accumulated(self, design: dict, prefix: str, rows: pd.DataFrame | None = None) -> np.ndarray:
        """Escalation statistic of the clean segment, or of event rows continuing from the clean state before each onset."""
        fitted, path = self.monitor(design, prefix)
        if rows is None:
            return (path[self.start:self.end] / fitted.scale).max(axis=1)
        return (self.event_paths(design, prefix, rows) / fitted.scale).max(axis=1)

    def event_paths(self, design: dict, prefix: str, rows: pd.DataFrame) -> np.ndarray:
        fitted, path = self.monitor(design, prefix)
        out = np.empty((len(rows), len(fitted.names)))
        x = fitted._standardise(rows)
        position = np.arange(len(rows))
        offsets, onsets = rows["offset"].to_numpy(), rows["onset"].to_numpy()
        state = path[onsets - 1].copy()
        for step in range(offsets.max() + 1):          # rows of one event are consecutive, so step s only needs the state of step s - 1
            at = position[offsets == step]
            before = state[at] if step == 0 else out[at - 1]
            moved = np.clip(before + np.nan_to_num(x[at]) - fitted.k, 0.0, fitted.cap) if fitted.method == "cusum" else (1 - fitted.k) * before + fitted.k * np.nan_to_num(x[at])
            out[at] = np.where(np.isnan(x[at]), before, moved)
        return out

    def channel_scores(self, detector: str, settings: dict, rows: pd.DataFrame | None) -> list[np.ndarray]:
        """Daily scores: one array for a single detector, two for the two-channel detectors."""
        target = self.clean_rows if rows is None else rows
        design = settings["escalation"]
        if detector in {"escalation", "cusum_rolling_z"}:
            return [self.accumulated(design, "z_" if detector == "escalation" else "r_", rows)]
        if detector in {"two_channel", "two_channel_rolling_z"}:
            return [self.static("ensemble_calibrated", target, settings), self.accumulated(design, "z_" if detector == "two_channel" else "r_", rows)]
        return [self.static(detector, target, settings)]


def alarms(scores: list[np.ndarray], thresholds: list[float]) -> np.ndarray:
    return np.any([np.nan_to_num(s, nan=-np.inf) >= t for s, t in zip(scores, thresholds)], axis=0)


def thresholds(clean: list[np.ndarray], budget: float = BUDGET) -> list[float]:
    return [alarm_threshold(s, budget / len(clean)) for s in clean]


def event_hits(rows: pd.DataFrame, flags: np.ndarray) -> pd.DataFrame:
    """One row per event: hit and delay in days (1 = first day)."""
    first = rows.loc[flags].groupby("event")["offset"].min()
    out = rows.groupby("event", sort=True)[["kind", "onset"]].first()
    out["delay"] = first + 1
    out["hit"] = out["delay"].notna()
    return out


def chance_level(flags: np.ndarray, length: int) -> float:
    """Share of clean blocks of this length that contain an alarm."""
    if len(flags) < length:
        return float("nan")
    return float((np.convolve(flags.astype(int), np.ones(length, int), "valid") > 0).mean())


# --- calibration (validation only) ----------------------------------------------------------------------
def weight_grid(step: float = 0.1) -> np.ndarray:
    n = round(1 / step)
    return np.array([(a, b, c, n - a - b - c) for a in range(n + 1) for b in range(n + 1 - a) for c in range(n + 1 - a - b)], dtype=float) / n


def calibrate_ensemble(instruments: list[Instrument]) -> dict:
    grid = weight_grid()
    table = np.zeros((len(AGGREGATORS), len(grid), len(instruments)))
    for i, ins in enumerate(instruments):
        rows = ins.family("single_day")
        n_pos, n_neg = len(rows), len(ins.clean_rows)
        y = np.r_[np.ones(n_pos, bool), np.zeros(n_neg, bool)]
        w = np.where(y, NOMINAL_POSITIVES / NOMINAL_NEGATIVES * n_neg / n_pos, 1.0)
        for a, how in enumerate(AGGREGATORS):
            scores = np.vstack([components(rows, ins.dims, how), components(ins.clean_rows, ins.dims, how)]) @ grid.T
            table[a, :, i] = [average_precision(scores[:, g], y, w) for g in range(len(grid))]
    mean = table.mean(axis=2)
    a, g = np.unravel_index(int(mean.argmax()), mean.shape)
    default = float(np.mean([single_day_metrics(ins.static("ensemble_default", ins.family("single_day"), {}), ins.static("ensemble_default", ins.clean_rows, {}))["pr_auc"] for ins in instruments]))
    return {"weights": {c: float(v) for c, v in zip(COMPONENTS, grid[g])}, "aggregator": AGGREGATORS[a], "validation_pr_auc": float(mean.max()), "validation_pr_auc_default": default,
            "settings_within_0.005_of_best": int((mean >= mean.max() - 0.005).sum()), "settings_tested": int(mean.size)}


def recall_on_validation(instruments: list[Instrument], detector: str, settings: dict, family: str = "several_days") -> dict[str, float]:
    by_class: dict[str, list[float]] = {}
    for ins in instruments:
        rows = ins.family(family)
        limits = thresholds(ins.channel_scores(detector, settings, None))
        hits = event_hits(rows, alarms(ins.channel_scores(detector, settings, rows), limits))
        by_class.setdefault(ins.asset_class, []).append(float(hits.groupby("kind")["hit"].mean().mean()))
    return {cls: float(np.mean(v)) for cls, v in by_class.items()}


def calibrate(instruments: list[Instrument]) -> dict:
    ensembles = {cls: calibrate_ensemble([i for i in instruments if i.asset_class == cls]) for cls in CLASSES}
    designs = []
    for design in DESIGN_GRID:
        recall = recall_on_validation(instruments, "two_channel", {"ensemble": ensembles, "escalation": design})
        designs.append({**design, "recall": recall, "mean_recall": float(np.mean(list(recall.values())))})
        for ins in instruments:
            ins._cusum.clear()
    designs.sort(key=lambda d: -d["mean_recall"])
    best = {k: designs[0][k] for k in ("method", "k", "clip", "cap", "channels")}
    reference = recall_on_validation(instruments, "ensemble_calibrated", {"ensemble": ensembles, "escalation": best})
    return {"experiment_id": EXPERIMENT_ID, "frozen_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "stage": "validation segment only; the test segment had not been scored",
            "criterion": {"ensemble": "mean PR-AUC on single-day anomalies per asset class", "escalation": "event recall of the two-channel detector on several-day anomalies at a 2 % alarm budget, mean over the three classes"},
            "budget": BUDGET, "ensemble": ensembles, "escalation": best,
            "validation_recall_several_days": {"two_channel": designs[0]["recall"], "ensemble_calibrated": reference},
            "designs_tested": len(designs), "designs": designs, "snapshot": snapshot_summary()}


def snapshot_summary() -> dict:
    manifest = research_data.load_manifest()
    return {"cutoff": manifest["cutoff"], "study_start": manifest["study_start"], "instruments": {iid: manifest["instruments"][iid]["sha1"] for chosen in manifest["sample"].values() for iid in chosen}}


# --- test report ---------------------------------------------------------------------------------------------
def evaluate_instrument(test: Instrument, validation: Instrument, settings: dict) -> dict:
    out: dict = {"asset_class": test.asset_class, "detectors": {}}
    single, several = test.family("single_day"), test.family("several_days")
    lengths = {kind: len(PATTERNS[kind][2]) for kind in several["kind"].unique()}
    for name in DETECTORS:
        limits = thresholds(validation.channel_scores(name, settings, None))
        clean = test.channel_scores(name, settings, None)
        flags = alarms(clean, limits)
        rate = float(flags.mean())
        s_scores, m_scores = test.channel_scores(name, settings, single), test.channel_scores(name, settings, several)
        s_hits, m_hits = event_hits(single, alarms(s_scores, limits)), event_hits(several, alarms(m_scores, limits))
        matched = thresholds(clean)                                              # threshold set on the clean test days themselves
        recall = float(s_hits.groupby("kind")["hit"].mean().mean())
        tp, fp = recall * NOMINAL_POSITIVES, rate * NOMINAL_NEGATIVES
        precision = tp / (tp + fp) if tp + fp else 0.0
        result = {
            "false_alarm_rate": rate, "thresholds": limits,
            "single_day": {"recall": recall, "precision": precision, "f1": 2 * precision * recall / (precision + recall) if precision + recall else 0.0,
                           "recall_at_matched_rate": float(event_hits(single, alarms(s_scores, matched)).groupby("kind")["hit"].mean().mean()),
                           "by_type": s_hits.groupby("kind")["hit"].mean().to_dict()},
            "several_days": {"recall": float(m_hits.groupby("kind")["hit"].mean().mean()), "recall_at_matched_rate": float(event_hits(several, alarms(m_scores, matched)).groupby("kind")["hit"].mean().mean()),
                             "chance": float(np.mean([chance_level(flags, n) for n in lengths.values()])), "delay": float(m_hits["delay"].median()) if m_hits["hit"].any() else None,
                             "by_type": m_hits.groupby("kind")["hit"].mean().to_dict()},
            "by_scale": {str(scale): {family: float(event_hits(rows := test.family(family, scale), alarms(test.channel_scores(name, settings, rows), limits)).groupby("kind")["hit"].mean().mean())
                                      for family in ("single_day", "several_days")} for scale in SCALES},
        }
        if len(clean) == 1:
            result["single_day"].update(single_day_metrics(s_scores[0], clean[0]))
            result["single_day"]["by_type_pr_auc"] = {k: single_day_metrics(s_scores[0][(single["kind"] == k).to_numpy()], clean[0])["pr_auc"] for k in single["kind"].unique()}
        out["detectors"][name] = result
    out["explanations"] = explanation_accuracy(test)
    out["escalation"] = escalation_quality(test, validation, settings)
    return out


def explanation_accuracy(ins: Instrument) -> dict | None:
    """Share of single-day anomalies whose top-ranked dimension belongs to a changed signal group (OHLCV instruments only)."""
    if ins.asset_class != "crypto":
        return None
    rows = ins.family("single_day")
    truth = rows["kind"].map(lambda k: set(PATTERNS[k][1]))
    groups = lambda prefix, dims: (dims, np.abs(rows[[f"{prefix}{d}" for d in dims]].to_numpy(dtype=float)))   # noqa: E731
    tops = {}
    for label, (dims, z) in {"fingerprint": groups("z_", ins.dims), "rolling_z": groups("r_", [d for d in ("return_1", "log_volume", "range_pct", "relative_return") if f"r_{d}" in rows])}.items():
        tops[label] = [SIGNAL_GROUP[dims[i]] for i in np.nan_to_num(z, nan=-1.0).argmax(axis=1)]
        tops[f"chance_{label}"] = None
        share = pd.Series([SIGNAL_GROUP[d] for d in dims]).value_counts(normalize=True)
        tops[f"chance_{label}"] = [sum(share.get(g, 0.0) for g in t) for t in truth]
    tops["isolation_forest_occlusion"] = [SIGNAL_GROUP[f] for f in rows["occlusion_top"]]
    frame = pd.DataFrame({"kind": rows["kind"].to_numpy()})
    for label, values in tops.items():
        frame[label] = values if label.startswith("chance") else [v in t for v, t in zip(values, truth)]
    by_type = frame.groupby("kind").mean()
    return {"overall": by_type.mean().to_dict(), "by_type": by_type.to_dict()}


def escalation_quality(test: Instrument, validation: Instrument, settings: dict) -> dict:
    """For detected several-day anomalies: is the driving channel of the right signal group, and how far is the estimated start from the true one?"""
    design, rows = settings["escalation"], test.family("several_days")
    fitted, clean_path = test.monitor(design, "z_")
    limit = alarm_threshold(validation.accumulated(design, "z_"), BUDGET / 2)
    ratio = test.event_paths(design, "z_", rows) / fitted.scale
    hits = event_hits(rows, ratio.max(axis=1) >= limit)
    start_of, correct, error = rows.reset_index(drop=True).groupby("event").head(1).index, [], []
    for base, (_, event) in zip(start_of, hits.iterrows()):
        if not event["hit"]:
            continue
        row = base + int(event["delay"]) - 1
        channel = int(ratio[row].argmax())
        correct.append(CHANNELS[fitted.names[channel]][2] in PATTERNS[event["kind"]][1])
        path = np.r_[clean_path[:int(event["onset"]), channel], ratio[base:row + 1, channel]]
        error.append(onset_position(path, len(path) - 1) - int(event["onset"]))
    return {"detected": len(correct), "driver_group_correct": float(np.mean(correct)) if correct else None, "onset_error_median": float(np.median(error)) if error else None,
            "onset_within_2": float(np.mean(np.abs(error) <= 2)) if error else None}


def interval(values: np.ndarray, rng: np.random.Generator) -> dict:
    values = np.asarray(values, dtype=float)
    values = values[~np.isnan(values)]
    if not len(values):
        return {"mean": None, "low": None, "high": None, "n": 0}
    means = values[rng.integers(0, len(values), (BOOTSTRAP, len(values)))].mean(axis=1)
    return {"mean": float(values.mean()), "low": float(np.quantile(means, 0.025)), "high": float(np.quantile(means, 0.975)), "n": len(values)}


def holm(p: dict[str, float]) -> dict[str, float]:
    ordered, adjusted, running = sorted(p.items(), key=lambda kv: kv[1]), {}, 0.0
    for rank, (name, value) in enumerate(ordered):
        running = max(running, min(1.0, (len(ordered) - rank) * value))
        adjusted[name] = running
    return adjusted


def paired_tests(per_instrument: dict, metric, reference: str, others: list[str]) -> dict:
    """Two-sided Wilcoxon signed-rank tests of `reference` against each other detector, Holm-adjusted over classes × detectors."""
    raw, detail = {}, {}
    for cls in CLASSES:
        rows = [r for r in per_instrument.values() if r["asset_class"] == cls]
        for other in others:
            difference = np.array([metric(r["detectors"][reference]) - metric(r["detectors"][other]) for r in rows])
            p = 1.0 if np.allclose(difference, 0) else float(wilcoxon(difference).pvalue)
            raw[f"{cls}|{other}"] = p
            detail[f"{cls}|{other}"] = {"mean_difference": float(difference.mean()), "better_on": int((difference > 0).sum()), "worse_on": int((difference < 0).sum()), "n": len(difference), "p": p}
    for key, value in holm(raw).items():
        detail[key]["p_holm"] = value
    return detail


def check_same_detectors(test: Instrument, validation: Instrument) -> None:
    """The refitted detectors must give the validation days the same scores as in the validation stage."""
    rows = slice(validation.start, validation.end)
    for column in (c for c in validation.clean if c.endswith(("_raw", "_norm")) or c.startswith(("z_", "r_"))):
        if not np.allclose(test.clean[column].iloc[rows], validation.clean[column].iloc[rows], rtol=1e-5, atol=1e-7, equal_nan=True):
            raise ValueError(f"{test.iid}: {column} differs between the validation and test stages")


def volatility_shift(ids: list[str]) -> dict:
    """Volatility of daily returns in the test segment relative to the validation segment (descriptive: explains threshold drift)."""
    ratios = []
    for iid in ids:
        bars = research_data.load_bars(iid)
        train_end, val_end = split_bounds(len(bars))
        returns = bars["close"].pct_change()
        ratios.append(float(returns.iloc[val_end:].std() / returns.iloc[train_end:val_end].std()))
    return {"median_ratio_test_to_validation": float(np.median(ratios)), "share_higher_in_test": float(np.mean(np.array(ratios) > 1))}


def report(settings: dict) -> dict:
    sample = research_data.load_manifest()["sample"]
    per_instrument = {}
    for cls in CLASSES:
        for iid in sample[cls]:
            test, validation = Instrument.load(iid, "test"), Instrument.load(iid, "validation")
            check_same_detectors(test, validation)
            per_instrument[iid] = evaluate_instrument(test, validation, settings)
    rng = np.random.default_rng(config.RANDOM_SEED)
    summary: dict = {}
    for cls in CLASSES:
        rows = [r for r in per_instrument.values() if r["asset_class"] == cls]
        summary[cls] = {"instruments": len(rows), "volatility": volatility_shift(sample[cls]), "detectors": {}}
        for name in DETECTORS:
            det = [r["detectors"][name] for r in rows]
            pick = lambda family, key: interval([np.nan if d[family].get(key) is None else d[family][key] for d in det], rng)   # noqa: E731
            summary[cls]["detectors"][name] = {
                "false_alarm_rate": interval([d["false_alarm_rate"] for d in det], rng),
                "single_day": {k: pick("single_day", k) for k in ("pr_auc", "roc_auc", "recall", "precision", "f1", "recall_at_matched_rate")},
                "several_days": {k: pick("several_days", k) for k in ("recall", "chance", "delay", "recall_at_matched_rate")},
                "recall_by_type": {k: float(np.mean([{**d["single_day"]["by_type"], **d["several_days"]["by_type"]}[k] for d in det])) for k in {**det[0]["single_day"]["by_type"], **det[0]["several_days"]["by_type"]}},
                "by_scale": {s: {f: float(np.mean([d["by_scale"][s][f] for d in det])) for f in ("single_day", "several_days")} for s in det[0]["by_scale"]},
            }
        quality = [r["escalation"] for r in rows]
        summary[cls]["escalation"] = {k: interval([np.nan if q[k] is None else q[k] for q in quality], rng) for k in ("driver_group_correct", "onset_error_median", "onset_within_2")}
        summary[cls]["escalation"]["detected_events"] = int(sum(q["detected"] for q in quality))
    crypto = [r["explanations"] for r in per_instrument.values() if r["explanations"]]
    methods = ("fingerprint", "rolling_z", "isolation_forest_occlusion", "chance_fingerprint", "chance_rolling_z")
    differences = np.array([e["overall"]["fingerprint"] - e["overall"]["isolation_forest_occlusion"] for e in crypto])
    explanations = {"overall": {m: interval([e["overall"][m] for e in crypto], rng) for m in methods},
                    "by_type": {m: {k: float(np.mean([e["by_type"][m][k] for e in crypto])) for k in crypto[0]["by_type"][m]} for m in methods},
                    "fingerprint_vs_occlusion": {"mean_difference": float(differences.mean()), "better_on": int((differences > 0).sum()), "n": len(differences), "p": float(wilcoxon(differences).pvalue)}}
    single = ["statistical", "isolation_forest", "lof", "lstm_ae", "fingerprint", "ensemble_default"]
    tests = {"H1_single_day_pr_auc_calibrated_vs": paired_tests(per_instrument, lambda d: d["single_day"]["pr_auc"], "ensemble_calibrated", single),
             "H2_several_days_recall_two_channel_vs": paired_tests(per_instrument, lambda d: d["several_days"]["recall"], "two_channel", single + ["ensemble_calibrated", "cusum_rolling_z", "two_channel_rolling_z"]),
             "cost_single_day_recall_two_channel_vs": paired_tests(per_instrument, lambda d: d["single_day"]["recall"], "two_channel", ["ensemble_calibrated"])}
    return {"experiment_id": EXPERIMENT_ID, "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "command": "py -3.12 -m ml.evaluation.controlled_report test",
            "protocol": "experiments/PROTOCOL.md §2", "random_seed": config.RANDOM_SEED, "frozen_settings_sha256": frozen_settings_hash(), "settings": {k: settings[k] for k in ("ensemble", "escalation", "budget")},
            "summary": summary, "explanations": explanations, "tests": tests, "per_instrument": per_instrument, "snapshot": snapshot_summary(),
            "limitations": ["Inserted anomalies are design choices; the results do not measure detection of real events (see EXP-05).",
                            "Real series contain genuine unusual days that count as false alarms, so false-alarm rates are upper bounds.",
                            "Only instruments that exist today with a complete five-year history are included (survivorship bias).",
                            "The design was informed by EXP-03, which used some of the same assets on another venue.",
                            "Precision and F1 are stated for 10 anomalies per 274 normal days and change with the base rate."]}


# --- output ---------------------------------------------------------------------------------------------------
def _ci(v: dict, digits: int = 3) -> str:
    return "n/a" if v["mean"] is None else f"{v['mean']:.{digits}f} [{v['low']:.{digits}f}, {v['high']:.{digits}f}]"


def markdown(result: dict) -> str:
    lines = [f"# {result['experiment_id']}", "", f"Generated {result['generated_at']} by `{result['command']}` (seed {result['random_seed']}, frozen settings sha256 `{result['frozen_settings_sha256'][:16]}`). Protocol: {result['protocol']}.", "",
             "Means over instruments with 95 % bootstrap intervals. Thresholds were set on clean validation days (2 % alarm budget) and applied unchanged to the test segment.", ""]
    for cls, block in result["summary"].items():
        ens = result["settings"]["ensemble"][cls]
        lines += [f"## {CLASS_LABEL[cls]} ({block['instruments']} instruments)", "", "Calibrated weights: " + ", ".join(f"{k} {v:.1f}" for k, v in ens["weights"].items()) + f"; fingerprint aggregation: {ens['aggregator']}.", "",
                  "| Detector | PR-AUC (single day) | ROC-AUC | Recall | Precision | F1 | Event recall (several days) | Chance | Delay (days) | False-alarm rate |", "|---|---|---|---|---|---|---|---|---|---|"]
        for name, d in block["detectors"].items():
            s, m = d["single_day"], d["several_days"]
            lines.append(f"| {name} | {_ci(s['pr_auc'])} | {_ci(s['roc_auc'])} | {_ci(s['recall'])} | {_ci(s['precision'])} | {_ci(s['f1'])} | {_ci(m['recall'])} | {_ci(m['chance'])} | {_ci(m['delay'], 1)} | {_ci(d['false_alarm_rate'], 4)} |")
        kinds = list(block["detectors"]["statistical"]["recall_by_type"])
        lines += ["", "Recall by anomaly type (validation thresholds):", "", "| Detector | " + " | ".join(kinds) + " |", "|---|" + "---|" * len(kinds)]
        lines += [f"| {name} | " + " | ".join(f"{d['recall_by_type'][k]:.2f}" for k in kinds) + " |" for name, d in block["detectors"].items()]
        e = block["escalation"]
        lines += ["", f"Escalation channel: {e['detected_events']} several-day anomalies detected; driving channel in the right signal group {_ci(e['driver_group_correct'], 2)}; "
                  f"median start error {_ci(e['onset_error_median'], 1)} days; start within two days {_ci(e['onset_within_2'], 2)}.", "",
                  f"Volatility of daily returns, test relative to validation segment: median ratio {block['volatility']['median_ratio_test_to_validation']:.2f}; higher in the test segment for {block['volatility']['share_higher_in_test']:.0%} of the instruments.", ""]
    x = result["explanations"]
    lines += ["## Explanations (crypto, single-day anomalies)", "", "Share of anomalies whose top-ranked dimension belongs to the changed signal group.", "", "| Method | Overall | " + " | ".join(x["by_type"]["fingerprint"]) + " |",
              "|---|---|" + "---|" * len(x["by_type"]["fingerprint"])]
    lines += [f"| {m} | {_ci(v)} | " + " | ".join(f"{q:.2f}" for q in x["by_type"][m].values()) + " |" for m, v in x["overall"].items()]
    lines += ["", f"Fingerprint against occlusion: mean difference {x['fingerprint_vs_occlusion']['mean_difference']:+.3f}, better on {x['fingerprint_vs_occlusion']['better_on']} of {x['fingerprint_vs_occlusion']['n']} instruments, p = {x['fingerprint_vs_occlusion']['p']:.2g} (Wilcoxon).", ""]
    for title, tests in result["tests"].items():
        lines += [f"## Tests: {title}", "", "| Class | Against | Mean difference | Better / worse on | p | p (Holm) |", "|---|---|---|---|---|---|"]
        lines += [f"| {CLASS_LABEL[k.split('|')[0]]} | {k.split('|')[1]} | {t['mean_difference']:+.3f} | {t['better_on']} / {t['worse_on']} of {t['n']} | {t['p']:.2g} | {t['p_holm']:.2g} |" for k, t in tests.items()]
        lines.append("")
    lines += ["## Limitations", ""] + [f"- {item}" for item in result["limitations"]]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("stage", choices=("calibrate", "test"))
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    config.EXPERIMENT_DIR.mkdir(parents=True, exist_ok=True)
    if args.stage == "calibrate":
        sample = research_data.load_manifest()["sample"]
        settings = calibrate([Instrument.load(iid, "validation") for iid in itertools.chain.from_iterable(sample[c] for c in CLASSES)])
        FROZEN_SETTINGS.write_text(json.dumps(settings, indent=2), encoding="utf-8")
        print(json.dumps({k: settings[k] for k in ("ensemble", "escalation", "validation_recall_several_days", "designs_tested")}, indent=2))
        for d in settings["designs"][:8]:
            print(f"{d['mean_recall']:.4f}", {k: d[k] for k in ("method", "k", "clip", "cap")}, "no benchmark channels" if d["channels"] else "all channels", {k: round(v, 3) for k, v in d["recall"].items()})
        return 0
    result = report(json.loads(FROZEN_SETTINGS.read_text(encoding="utf-8")))
    (config.EXPERIMENT_DIR / f"{EXPERIMENT_ID}.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    text = markdown(result)
    (config.EXPERIMENT_DIR / f"{EXPERIMENT_ID}.md").write_text(text, encoding="utf-8")
    print(text)
    return 0


__all__ = ["Instrument", "average_precision", "calibrate", "report", "channel_matrix"]

if __name__ == "__main__":
    raise SystemExit(main())
