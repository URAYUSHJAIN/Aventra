"""EXP-04: controlled anomalies in real series (experiments/PROTOCOL.md §2). Scoring part; the analysis is in controlled_report.py.

    py -3.12 -m ml.evaluation.controlled --segment validation      # rows after the validation segment are never loaded
    py -3.12 -m ml.evaluation.controlled --segment test            # refuses to run without the frozen settings

One anomaly is inserted per copy of the real series. Everything before its first day is identical to the clean series, so
only the changed rows have to be scored: features are recomputed on a slice, the fingerprint continues from the clean
baseline history, and the detectors (fitted once on the clean training segment) score the changed rows. The unit tests check
that this gives the same numbers as recomputing the whole series.
Output: one pickle per instrument in data/external/research_snapshot/scores/ (git-ignored, rebuilt by this command).
"""
from __future__ import annotations

import argparse
import hashlib
import logging
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass

import numpy as np
import pandas as pd

from ml import config
from ml.anomaly.detectors import UnsupervisedDetector
from ml.anomaly.statistical import rolling_zscores
from ml.evaluation import research_data
from ml.evaluation.synthetic import split_bounds
from ml.features.engineering import compute_features
from ml.features.sets import FEATURE_SETS, select_set
from ml.fingerprint.baseline import compute_fingerprint, rolling_robust_baseline

logger = logging.getLogger(__name__)
SCORE_DIR = research_data.SNAPSHOT_DIR / "scores"
FROZEN_SETTINGS = config.EXPERIMENT_DIR / "EXP-04_frozen_settings.json"
EVENTS_PER_TYPE = 40
SCALES = (0.5, 0.75, 1.0, 1.5)
SLICE = 300                       # rows of context before an event; covers every window (RSI smoothing weight after 300 rows: 2e-10)
PROFILES = {"crypto": {"has_ohlc": True, "has_volume": True, "value_kind": "price", "calendar": "24/7", "timezone": "UTC"},
            "forex": {"has_ohlc": False, "has_volume": False, "value_kind": "reference_rate", "calendar": "24/5", "timezone": "UTC"},
            "mutual_fund": {"has_ohlc": False, "has_volume": False, "value_kind": "nav", "calendar": "XBOM", "timezone": "Asia/Kolkata"}}
ROLLING_DIMS = ("return_1", "log_volume", "range_pct", "relative_return")     # inputs of the ordinary z-score ablation
SIGNAL_GROUP = {"return_1": "price", "log_return": "price", "return_5": "price", "relative_return": "price", "ma20_distance": "price", "rsi_14": "price",
                "drawdown": "price", "gap_pct": "price", "log_volume": "volume", "volume_ratio": "volume", "volatility_20": "volatility", "range_pct": "volatility"}

# One entry per day: (extra return in σ, volume multiplier, range multiplier, amplification of the day's own return)
_DAY = lambda ret=0.0, vol=1.0, rng=1.0, amp=1.0: (ret, vol, rng, amp)   # noqa: E731
PATTERNS = {
    "price_jump_up": ("single_day", ("price",), [_DAY(ret=5)]),
    "price_jump_down": ("single_day", ("price",), [_DAY(ret=-5)]),
    "volume_spike": ("single_day", ("volume",), [_DAY(vol=4)]),
    "range_spike": ("single_day", ("volatility",), [_DAY(rng=3)]),
    "combined": ("single_day", ("price", "volume"), [_DAY(ret=-4, vol=3)]),
    "drift_up": ("several_days", ("price",), [_DAY(ret=1.25)] * 5),
    "drift_down": ("several_days", ("price",), [_DAY(ret=-1.25)] * 5),
    "volume_buildup": ("several_days", ("volume",), [_DAY(vol=v) for v in (1.4, 1.8, 2.2, 2.6, 3.0)]),
    "run_up_reversal": ("several_days", ("price", "volume"), [_DAY(2, 1.5), _DAY(2, 2), _DAY(2, 3), _DAY(-5, 3)]),
    "volatility_regime": ("several_days", ("volatility",), [_DAY(rng=2.5, amp=2.5)] * 8),
}
NEEDS_VOLUME, NEEDS_OHLC = {"volume_spike", "combined", "volume_buildup"}, {"range_spike"}


def types_for(profile: dict) -> list[str]:
    """Anomaly types the instrument's data can express."""
    return [k for k in PATTERNS if not (k in NEEDS_VOLUME and not profile["has_volume"]) and not (k in NEEDS_OHLC and not profile["has_ohlc"])]


def apply_pattern(bars: pd.DataFrame, t: int, kind: str, sigma: float, scale: float = 1.0, has_ohlc: bool = True) -> pd.DataFrame:
    """Copy of `bars` up to the last day of the anomaly. Return sizes scale linearly, volume/range/amplification factors by exponent."""
    days = PATTERNS[kind][2]
    out = bars.iloc[:t + len(days)].copy().reset_index(drop=True)
    o, h, l, c, v = (out[name].to_numpy(dtype=float).copy() for name in ("open", "high", "low", "close", "volume"))
    level, clean_close = 1.0, c.copy()
    for i, (ret, vol, rng, amp) in enumerate(days):
        row = t + i
        own = clean_close[row] / clean_close[row - 1] - 1
        previous_level, amplified = level, 1 + own * amp ** scale
        level *= (amplified / (1 + own)) * (1 + ret * scale * sigma)
        c[row] = clean_close[row] * level
        if has_ohlc:
            o[row], high, low = o[row] * previous_level, h[row] * level, l[row] * level
            if rng != 1.0:
                half = (high - low) / 2 * rng ** scale
                high, low = c[row] + half, c[row] - half
            h[row], l[row] = max(high, o[row], c[row]), max(min(low, o[row], c[row]), 0.01 * min(o[row], c[row]))
        if vol != 1.0 and not np.isnan(v[row]):
            v[row] *= vol ** scale
    out["open"], out["high"], out["low"], out["close"], out["volume"] = o, h, l, c, v
    return out


@dataclass
class Context:
    """Everything about one instrument that does not change between inserted anomalies."""
    iid: str
    asset_class: str
    profile: dict
    bars: pd.DataFrame
    feature_set: dict
    feats: pd.DataFrame
    fp: pd.DataFrame
    dims: list[str]
    guarded: dict          # per dimension: the values that entered the baseline history
    benchmark_return: np.ndarray | None
    train_end: int
    val_end: int
    sigma: float
    detectors: dict


def guarded_values(values: np.ndarray, fp: pd.DataFrame, dim: str) -> np.ndarray:
    """Values as they entered the fingerprint's history (clipped beyond the guard)."""
    z, median, scale = (fp[f"{name}_{dim}"].to_numpy(dtype=float) for name in ("z", "median", "scale"))
    clipped = median + np.sign(z) * config.FINGERPRINT_GUARD_Z * scale
    return np.where(np.abs(np.nan_to_num(z)) > config.FINGERPRINT_GUARD_Z, clipped, values)


def build_context(iid: str, asset_class: str, bars: pd.DataFrame, benchmark: pd.DataFrame | None, train_end: int, val_end: int, include_lstm: bool = True) -> Context:
    profile = PROFILES[asset_class]
    feature_set = FEATURE_SETS[select_set(profile)]
    feats = compute_features(bars, benchmark, profile)
    fp, meta = compute_fingerprint(feats, feature_set["fingerprint"])
    train = feats.iloc[:train_end]
    detectors = {kind: UnsupervisedDetector(kind).fit(train, feature_set["detector"]) for kind in ("isolation_forest", "lof")}
    if include_lstm:
        import torch
        from ml.anomaly.lstm_autoencoder import LstmAutoencoderDetector
        torch.set_num_threads(1)
        detectors["lstm_ae"] = LstmAutoencoderDetector(seed=config.RANDOM_SEED).fit(train, feature_set["detector"])
    bench_return = (feats["return_1"] - feats["relative_return"]).to_numpy(dtype=float) if benchmark is not None else None
    return Context(iid, asset_class, profile, bars, feature_set, feats, fp, meta["dimensions"],
                   {d: guarded_values(feats[d].to_numpy(dtype=float), fp, d) for d in meta["dimensions"]}, bench_return, train_end, val_end,
                   float(train["return_1"].std()), detectors)


def event_features(ctx: Context, changed: pd.DataFrame, t: int) -> pd.DataFrame:
    """Features of the rows [t - SLICE, end) of a changed copy, equal to a full recomputation."""
    first = max(t - SLICE, 0)
    feats = compute_features(changed.iloc[first:], None, ctx.profile)
    peak_before = ctx.bars["close"].iloc[:first].max() if first else 0.0
    close = feats["close"].to_numpy(dtype=float)
    feats["drawdown"] = close / np.maximum(np.maximum.accumulate(close), peak_before) - 1
    if ctx.benchmark_return is not None:
        feats["relative_return"] = feats["return_1"] - ctx.benchmark_return[first:first + len(feats)]
    feats.index = np.arange(first, first + len(feats))
    return feats


def event_fingerprint(ctx: Context, feats: pd.DataFrame, t: int) -> dict[str, np.ndarray]:
    """Robust z-scores of the rows from t on, continuing from the clean baseline history."""
    window, out = config.FINGERPRINT_WINDOW, {}
    for dim in ctx.dims:
        history = ctx.guarded[dim][:t]
        history = history[~np.isnan(history)][-window:]
        values = feats[dim].loc[t:].to_numpy(dtype=float)
        out[f"z_{dim}"] = rolling_robust_baseline(np.concatenate([history, values]), window=window, min_history=min(window, len(history)))["z"][len(history):]
    return out


def choose_onsets(rng: np.random.Generator, start: int, end: int, length: int, count: int) -> np.ndarray:
    eligible = np.arange(start, end - length + 1)
    return np.sort(rng.choice(eligible, size=min(count, len(eligible)), replace=False))


def occlusion_top_feature(detector: UnsupervisedDetector, rows: pd.DataFrame, reference: pd.Series) -> list[str]:
    """Isolation Forest attribution: the feature whose replacement by its training median lowers the anomaly score most."""
    base = detector.raw_scores(rows)
    drops = []
    for column in detector.feature_columns:
        masked = rows.copy()
        masked[column] = reference[column]
        drops.append(base - detector.raw_scores(masked))
    return [detector.feature_columns[i] for i in np.argmax(np.column_stack(drops), axis=1)]


def score_rows(ctx: Context, feats: pd.DataFrame, rows: np.ndarray) -> pd.DataFrame:
    """Detector scores of clean rows (positions in the series)."""
    out = pd.DataFrame(index=rows)
    for name in ("isolation_forest", "lof"):
        raw = ctx.detectors[name].raw_scores(feats.loc[rows])
        out[f"{name}_raw"], out[f"{name}_norm"] = raw, ctx.detectors[name].normalizer.transform(raw)
    if "lstm_ae" in ctx.detectors:
        out["lstm_ae_raw"] = pd.Series(ctx.detectors["lstm_ae"]._raw(feats), index=feats.index).loc[rows]
    return out


def clean_scores(ctx: Context, start: int, end: int) -> pd.DataFrame:
    """z-scores of every row and detector scores of the rows [start, end) of the unmodified series."""
    rolling = rolling_zscores(ctx.feats, [d for d in ROLLING_DIMS if ctx.feats[d].notna().any()]).rename(columns=lambda c: c.replace("stat_z_", "r_"))
    clean = pd.concat([ctx.fp[[f"z_{d}" for d in ctx.dims]], rolling], axis=1)
    clean["statistical_raw"] = rolling_zscores(ctx.feats, ctx.feature_set["statistical"]).abs().max(axis=1)
    return clean.join(score_rows(ctx, ctx.feats, np.arange(start, end)))


def score_instrument(iid: str, asset_class: str, index: int, segment: str, include_lstm: bool = True) -> dict:
    started = time.perf_counter()
    bars = research_data.load_bars(iid)
    train_end, val_end = split_bounds(len(bars))
    if segment == "validation":
        bars = bars.iloc[:val_end].reset_index(drop=True)          # test rows are not even loaded into the context
    start, end = (train_end, val_end) if segment == "validation" else (val_end, len(bars))
    benchmark = research_data.load_bars("CRYPTO:CB-BTC-USD") if asset_class == "crypto" and iid != "CRYPTO:CB-BTC-USD" else None
    if benchmark is not None:
        benchmark = benchmark[benchmark["timestamp"] <= bars["timestamp"].iloc[-1]].reset_index(drop=True)
    ctx = build_context(iid, asset_class, bars, benchmark, train_end, val_end, include_lstm)
    clean = clean_scores(ctx, train_end, end)                        # the test stage re-scores the validation days: controlled_report checks that they are unchanged

    rng = np.random.default_rng(config.RANDOM_SEED * 1000 + index * 10 + (0 if segment == "validation" else 1))
    frames, lstm, event_id = [], [], 0
    for kind in types_for(ctx.profile):
        family, _, days = PATTERNS[kind]
        for t in choose_onsets(rng, start, end, len(days), EVENTS_PER_TYPE):
            for scale in SCALES:
                feats = event_features(ctx, apply_pattern(ctx.bars, int(t), kind, ctx.sigma, scale, ctx.profile["has_ohlc"]), int(t))
                rows = feats.loc[t:].copy()
                rows = rows.assign(**event_fingerprint(ctx, feats, int(t)))
                recent = feats.loc[t - config.ROLLING_WINDOW - 1:]
                roll = rolling_zscores(recent, [d for d in ROLLING_DIMS if d in feats and feats[d].notna().any()]).loc[t:]
                rows = rows.assign(**{c.replace("stat_z_", "r_"): roll[c] for c in roll}, statistical_raw=rolling_zscores(recent, ctx.feature_set["statistical"]).loc[t:].abs().max(axis=1))
                if "lstm_ae" in ctx.detectors:
                    lstm.append(ctx.detectors["lstm_ae"]._raw(feats.loc[t - 25:])[-len(days):])
                frames.append(rows.assign(event=event_id, kind=kind, family=family, scale=scale, onset=int(t), offset=np.arange(len(days))))
                event_id += 1
    events = pd.concat(frames, ignore_index=True)
    for name in ("isolation_forest", "lof"):
        raw = ctx.detectors[name].raw_scores(events)
        events[f"{name}_raw"], events[f"{name}_norm"] = raw, ctx.detectors[name].normalizer.transform(raw)
    if lstm:
        events["lstm_ae_raw"] = np.concatenate(lstm)
    single = (events["family"] == "single_day") & (events["scale"] == 1.0)
    events["occlusion_top"] = None
    events.loc[single, "occlusion_top"] = occlusion_top_feature(ctx.detectors["isolation_forest"], events.loc[single], ctx.feats.iloc[:train_end].median(numeric_only=True))
    keep = [c for c in events if c.startswith(("z_", "r_")) or c.endswith(("_raw", "_norm")) or c in {"event", "kind", "family", "scale", "onset", "offset", "occlusion_top"}]
    return {"instrument_id": iid, "asset_class": asset_class, "segment": segment, "rows": len(bars), "train_end": train_end, "val_end": val_end, "start": start, "end": end,
            "sigma": ctx.sigma, "dims": ctx.dims, "dates": [str(d.date()) for d in ctx.feats["trading_date"]], "data_sha1": research_data.load_manifest()["instruments"][iid]["sha1"],
            "clean": clean, "events": events[keep], "seconds": round(time.perf_counter() - started, 1)}


def score_path(iid: str, segment: str):
    return SCORE_DIR / f"{segment}__{iid.replace(':', '__')}.pkl"


def _job(args: tuple) -> tuple[str, float, int]:
    iid, asset_class, index, segment, include_lstm = args
    result = score_instrument(iid, asset_class, index, segment, include_lstm)
    pd.to_pickle(result, score_path(iid, segment))
    return iid, result["seconds"], int(result["events"]["event"].nunique())


def frozen_settings_hash() -> str:
    if not FROZEN_SETTINGS.exists():
        raise SystemExit(f"{FROZEN_SETTINGS.name} is missing: run the validation stage and freeze the settings before scoring the test segment.")
    return hashlib.sha256(FROZEN_SETTINGS.read_bytes()).hexdigest()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--segment", choices=("validation", "test"), required=True)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--no-lstm", action="store_true")
    parser.add_argument("--only", help="Comma-separated instrument IDs (debugging)")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s", stream=sys.stdout)
    if args.segment == "test":
        logger.info("frozen settings sha256 %s", frozen_settings_hash())
    SCORE_DIR.mkdir(parents=True, exist_ok=True)
    sample = research_data.load_manifest()["sample"]
    jobs = [(iid, cls, i, args.segment, not args.no_lstm) for i, (iid, cls) in enumerate((iid, cls) for cls, chosen in sample.items() for iid in chosen)]
    if args.only:
        jobs = [j for j in jobs if j[0] in set(args.only.split(","))]
    failures = 0
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(_job, job): job[0] for job in jobs}
        for done, future in enumerate(as_completed(futures), 1):
            try:
                iid, seconds, count = future.result()
                logger.info("%d/%d %s: %d anomalies scored in %.0f s", done, len(jobs), iid, count, seconds)
            except Exception:
                failures += 1
                logger.exception("%s failed", futures[future])
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
