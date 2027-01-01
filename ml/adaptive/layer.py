"""Adaptive layer: is the market turbulent, or is this asset unusual?

Additional signals beside the evaluated pipeline: an adaptive limit for the deployed ensemble score, three deviation metrics, a map of
the recent behaviour, sentiment dynamics and alerts. It reads the pipeline's intermediate results and never changes a score, a flag or
a risk value. Everything compared with day t comes from earlier rows; models fitted once (PCA, autoencoder) use rows before `start`.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from ml import config
from ml.adaptive import alerts as al
from ml.adaptive.attribution import empty, explain_distance, explain_scores, feature_contributions
from ml.adaptive.deviation import MahalanobisBaseline, deviation_paths, past_rows
from ml.adaptive.limits import LimitSettings, adaptive_limits, trailing_rank
from ml.adaptive.regime import macro_positions, macro_view, regime_frame, request_macro
from ml.adaptive.sentiment import build_sentiment
from ml.adaptive.trajectory import TrajectoryMap
from ml.adaptive.vae import InsufficientVaeData, VaeModel, fit_vae
from ml.adaptive.vector import build_vector
from ml.anomaly.ensemble import combine
from ml.data.calendars import session_bounds
from ml.instruments import ids
from ml.pipelines import artifacts

logger = logging.getLogger(__name__)
NOTICE = "Additional signals. They do not change the anomaly score, the 0.65 threshold or the risk score."
METRICS = {
    "mahalanobis": ("Mahalanobis distance", "Distance from the asset's normal centre, allowing for how its signals move together."),
    "cosine": ("Cosine dissimilarity", "Compares the mix of deviations, not their size. Noisy on quiet days."),
    "vae": ("Autoencoder reconstruction error", "How badly a variational autoencoder trained on earlier days reproduces this day."),
}
METRIC_LIMITS = {"mahalanobis": (0.0, float("inf")), "cosine": (0.0, 1.0), "vae": (0.0, float("inf"))}     # floor, cap
TONES = {"calm_usual": "positive", "turbulent_usual": "warning", "calm_unusual": "elevated", "turbulent_unusual": "negative", "not_scored": "neutral",
         "flagged_fixed_only": "elevated", "escalation_alert": "elevated"}
TERMS_REASON = "the terms of the data source do not allow fitting a model on its data."
NOT_PERMITTED = f"Not used: {TERMS_REASON}"
NO_VARIATION = "Every signal was constant or almost constant in the baseline period, so there is no normal variation to compare the latest day with."


def _num(value, digits: int = 4):
    return None if value is None or not np.isfinite(value) else round(float(value), digits)


def _header(status: str, reason: str | None = None) -> dict:
    return {"status": status, "reason": reason, "version": config.ADAPTIVE_VERSION, "validated": False, "notice": NOTICE}


# --- scores and models ----------------------------------------------------------------------------------------------------
def score_history(feats: pd.DataFrame, fp: pd.DataFrame, stat: pd.DataFrame, ens: pd.DataFrame, detector, start: int) -> np.ndarray:
    """Ensemble score of every row. Before `start` the Isolation Forest part is in-sample: those rows only serve as history for limits."""
    before = slice(0, start)
    forest = detector.score(feats.iloc[before]) if detector is not None and start else np.full(start, np.nan)
    past = combine(pd.DataFrame({"statistical": stat["statistical_score"].iloc[before].to_numpy(), "fingerprint": fp["fingerprint_score"].iloc[before].to_numpy(),
                                 "isolation_forest": forest}))["anomaly_score"].to_numpy()
    return np.concatenate([past, ens["anomaly_score"].to_numpy(dtype=float)[start:]])


def fit_or_load_vae(key: str, vectors: pd.DataFrame, complete: np.ndarray, dates: pd.Series, start: int, source: str) -> tuple[VaeModel, dict]:
    rows = np.flatnonzero(complete[:start])
    train = vectors.iloc[rows]
    if len(rows) < config.VAE_PARAMS["min_rows"]:
        raise InsufficientVaeData(f"The autoencoder needs at least {config.VAE_PARAMS['min_rows']} complete earlier days; {len(rows)} are available.")
    data_hash = artifacts.training_data_hash(train, list(train.columns))
    model, metadata = artifacts.load_detector(key, "vae", str(dates.iloc[start].date()), list(train.columns), data_hash)
    if model is not None and metadata.get("parameters") == config.VAE_PARAMS and metadata.get("random_seed") == config.RANDOM_SEED:
        return model, {**metadata, "loaded_from_artifact": True}
    model = fit_vae(train.to_numpy(dtype=float), list(train.columns))
    return model, {**artifacts.save_detector(key, model, str(dates.iloc[rows[-1]].date()), source, data_hash), "loaded_from_artifact": False}


def _vae_errors(instrument: dict, vectors: pd.DataFrame, complete: np.ndarray, dates: pd.Series, start: int, source: str) -> tuple[np.ndarray, str, str | None, dict | None]:
    """(errors, metric status, reason, model description). Any failure only removes this metric."""
    errors = np.full(len(vectors), np.nan)
    if not config.vae_enabled():
        return errors, "disabled", "The autoencoder is switched off (AVENTRA_VAE=0).", None
    if not len(vectors.columns):
        return errors, "not_scored", NO_VARIATION, None
    try:
        model, meta = fit_or_load_vae(ids.safe_key(instrument["instrument_id"]), vectors, complete, dates, start, source)
        errors[complete] = model.errors(vectors.to_numpy(dtype=float)[complete])
    except InsufficientVaeData as error:
        return errors, "insufficient_history", str(error), None
    except Exception:
        logger.exception("VAE failed for %s", instrument["instrument_id"])
        return np.full(len(vectors), np.nan), "failed", "The autoencoder could not be fitted or loaded.", None
    return errors, "ok", None, {"model_version": meta["model_version"], "n_train": meta["n_train"], "latent": meta["parameters"]["latent"], "seed": meta["random_seed"],
                                "loaded_from_artifact": meta["loaded_from_artifact"]}


# --- verdict --------------------------------------------------------------------------------------------------------------
def day_state(score: float, rank: float, unusual: bool, fixed: bool = False, escalating: bool = False) -> str:
    """unusual: beyond the asset's own limit or by consensus of the metrics; it takes priority over the fixed threshold and over a build-up."""
    if np.isnan(score):
        return "not_scored"
    if not unusual and (fixed or escalating):
        return "flagged_fixed_only" if fixed else "escalation_alert"
    turbulent = not np.isnan(rank) and rank >= config.REGIME_TURBULENT
    return f"{'turbulent' if turbulent else 'calm'}_{'unusual' if unusual else 'usual'}"


def build_verdict(name: str, state: str, regime: str, rank: float, observations: int, score: float, limit: float, beyond: int, consensus: bool, in_progress: bool,
                  metrics_missing: bool = False, since: str | None = None, learning: bool = True) -> dict:
    """metrics_missing: too few deviation metrics for a consensus; since: start of the build-up behind an escalation alert."""
    period = {"calm": ", in an otherwise calm period", "normal": ", in a normal period"}.get(regime, "")
    headline = {"calm_usual": f"{name}'s score is within its normal range." if metrics_missing else f"Nothing unusual: {name} is behaving normally.",
                "flagged_fixed_only": f"Flagged by the fixed limit, but within {name}'s own adjusted range.",
                "escalation_alert": f"No single unusual day, but unusual behaviour has built up since {al.long_date(since)}." if since else "No single unusual day, but unusual behaviour has built up.",
                "calm_unusual": f"Unusual for {name}{period}.",
                "turbulent_usual": f"The market is turbulent, but {name} is within its adjusted range.",
                "turbulent_unusual": "Unusual even for the current turbulent period.", "not_scored": "The latest day could not be scored."}[state]
    if state == "not_scored":
        detail = ["A required input of the latest day is missing."]
    else:
        detail = [f"20-day volatility is higher than on {rank * 100:.0f} % of the previous {observations} days." if not np.isnan(rank)
                  else f"The volatility regime is unknown: fewer than {config.ADAPTIVE_MIN_HISTORY} earlier days."]
        above = score >= limit
        shown, bound = al.pair(score, limit)
        text = f"The score {shown} is {'above' if above else 'below'} today's limit of {bound}"
        if not above and score >= config.ANOMALY_THRESHOLD:
            text += f", but above the fixed threshold of {config.ANOMALY_THRESHOLD:g}"
        detail.append(text + ".")
        if consensus:
            detail.append(f"{beyond} of 3 deviation metrics are beyond their limits.")
    if metrics_missing:
        detail.append("Deviation metrics could not be evaluated today." if learning else "The metrics that need a fitted model are not used for this data source.")
    if in_progress:
        detail.append("The day is still in progress.")
    return {"state": state, "headline": headline, "detail": " ".join(detail), "tone": "neutral" if metrics_missing and learning and TONES[state] == "positive" else TONES[state]}


# --- attribution of the existing assessments --------------------------------------------------------------------------------
def attach_attributions(assessed: list[tuple[int, dict]], feats, fp, dims, weights, stat, ens, detector, start: int) -> None:
    """Add `attribution` to the current assessment and to every event. A failure is stated and never breaks the analysis."""
    try:
        found = explain_scores([i for i, _ in assessed], feats, fp, dims, weights, stat, ens, detector, start)
    except Exception:
        logger.exception("Attribution failed")
        found = {i: empty("failed", "The attribution could not be computed.") for i, _ in assessed}
    for i, assessment in assessed:
        assessment["attribution"] = found[i]


# --- the layer --------------------------------------------------------------------------------------------------------------
def build_adaptive(instrument: dict, feats: pd.DataFrame, fp: pd.DataFrame, dims: list[str], stat: pd.DataFrame, ens: pd.DataFrame, detector, feature_set: dict, start: int,
                   escalation: dict, build_ups: list, news: dict, assess, assessments: dict[int, dict] | None = None, source: str = "unknown", now: datetime | None = None, learning: bool = True) -> dict:
    """The `adaptive` block. assess(i): existing assessment of one row; assessments: those already computed (events and current day).
    learning=False leaves out everything that fits a model (config.UNTRAINED_PROVIDERS)."""
    try:
        return _build(instrument, feats.reset_index(drop=True), fp.reset_index(drop=True), dims, stat.reset_index(drop=True), ens.reset_index(drop=True), detector, feature_set, start,
                      escalation, build_ups, news, assess, dict(assessments or {}), source, now or datetime.now(timezone.utc), learning)
    except Exception:
        logger.exception("Adaptive layer failed for %s", instrument.get("instrument_id"))
        return _header("failed", "internal_error")


def _build(instrument, feats, fp, dims, stat, ens, detector, feature_set, start, escalation, build_ups, news, assess, assessments, source, now, learning) -> dict:
    n, last, dates = len(feats), len(feats) - 1, feats["trading_date"]
    days = [d.strftime("%Y-%m-%d") for d in dates]
    settings = LimitSettings()
    scores = score_history(feats, fp, stat, ens, detector, start)

    collect_macro, positions = request_macro(instrument), None
    if config.MACRO_WEIGHT:      # needed for the limit; as mere context it is collected at the end, after the other work
        macro_series, _ = collect_macro()
        positions = macro_positions(macro_series, dates) if macro_series is not None else None
    regime = regime_frame(feats, positions)
    limits = adaptive_limits(scores, regime["position"], settings, first=start)
    limit, rank = limits["limit"].to_numpy(), regime["volatility_rank"].to_numpy()
    if np.isnan(limit[last]):
        return _header("insufficient_history", f"The adaptive limit needs at least {settings.min_history} earlier scores; {int(limits['observations'].iloc[last])} are available.")

    # deviations: the paths start one window before the scoring window, so that its first day already has a history to be compared with
    vectors, meta = build_vector(feats, fp, dims, start)
    used, complete = meta["dimensions"], meta["complete"]
    u = vectors.to_numpy(dtype=float)
    first = max(0, start - settings.window)
    distance, cosine = deviation_paths(u, complete, first, learning=learning)
    vae_errors, vae_status, vae_reason, vae_model = (_vae_errors(instrument, vectors, complete, dates, start, source) if learning
                                                     else (np.full(n, np.nan), "disabled", NOT_PERMITTED, None))
    values = {"mahalanobis": distance, "cosine": cosine, "vae": vae_errors}
    percentile = {k: trailing_rank(v, first=start) for k, v in values.items()}
    metric_limits = {k: adaptive_limits(v, regime["position"], LimitSettings(floor=METRIC_LIMITS[k][0], cap=METRIC_LIMITS[k][1]), first=start)["limit"].to_numpy() for k, v in values.items()}
    beyond = {k: np.nan_to_num(values[k], nan=-np.inf) >= np.nan_to_num(metric_limits[k], nan=np.inf) for k in values}
    beyond_count = np.sum(list(beyond.values()), axis=0)

    flags = {"fixed_threshold": scores >= config.ANOMALY_THRESHOLD, "adaptive_limit": np.nan_to_num(scores, nan=-np.inf) >= np.nan_to_num(limit, nan=np.inf),
             "deviation_consensus": beyond_count >= config.CONSENSUS_MIN, "escalation": np.zeros(n, dtype=bool)}
    starts = {a["date"] for a in escalation.get("alerts") or []}
    flags["escalation"][[i for i in range(start, n) if days[i] in starts]] = True
    triggers = {i: [name for name in flags if flags[name][i]] for i in range(start, n)}
    escalating = {i for i in range(start, n) if flags["escalation"][i] or (build_ups[i] or {}).get("stage") == "alert"}      # the first day of an alert and every day it lasts
    states = {i: day_state(scores[i], rank[i], bool(flags["adaptive_limit"][i] or flags["deviation_consensus"][i]), bool(flags["fixed_threshold"][i]), i in escalating) for i in range(start, n)}
    deviations = _deviations(u, complete, used, meta["excluded_dimensions"], last, values, percentile, metric_limits, beyond, int(beyond_count[last]), vae_status, vae_reason, vae_model, learning)

    points, trajectory = _trajectory(u, complete, used, start) if learning else (None, {"status": "not_available", "reason": TERMS_REASON, "axes": [], "region": None, "plane_share": None})
    in_progress = instrument.get("calendar_code") == "24/7" and days[last] == now.strftime("%Y-%m-%d")
    window = np.arange(start, n)
    judged = window[~np.isnan(limit[window]) & ~np.isnan(scores[window])]
    fixed, adaptive = flags["fixed_threshold"][judged], flags["adaptive_limit"][judged]
    observations = int(regime["observations"].iloc[last])

    block = {
        **_header("ok"),
        "verdict": build_verdict(al.display_name(instrument), states[last], regime["regime"].iloc[last], rank[last], observations, scores[last], limit[last], int(beyond_count[last]),
                                 bool(flags["deviation_consensus"][last]), in_progress,
                                 metrics_missing=sum(m["status"] == "ok" for m in deviations["metrics"]) < config.CONSENSUS_MIN, since=(build_ups[last] or {}).get("started") or days[last], learning=learning),
        "current": {"date": days[last], "in_progress": in_progress, "score": _num(scores[last]), "score_status": "not_scored" if np.isnan(scores[last]) else "scored",
                    "fixed_limit": config.ANOMALY_THRESHOLD, "limit": _num(limit[last]), "base_quantile": _num(limits["base_quantile"].iloc[last]),
                    "ewma_return_z": _num(_return_z(vectors)[last], 2), "triggers": triggers[last]},
        "regime": {"label": regime["regime"].iloc[last], "volatility_rank": _num(rank[last]), "volatility": _num(regime["volatility"].iloc[last], 6), "observations": observations,
                   "limit_factor": round(1 + settings.gain * float(regime["position"].iloc[last]), 4), "macro": macro_view(*collect_macro(), dates.iloc[last])},
        "limit_method": {"alpha": settings.alpha, "regime_gain": settings.gain, "floor": settings.floor, "cap": settings.cap, "window": settings.window, "min_history": settings.min_history,
                         "settings_source": config.ADAPTIVE_SETTINGS_SOURCE, "window_days": n - start, "fixed_flags": int(fixed.sum()), "adaptive_flags": int(adaptive.sum()),
                         "only_fixed": int((fixed & ~adaptive).sum()), "only_adaptive": int((adaptive & ~fixed).sum()), "alarm_share": _num(adaptive.mean()), "target_share": settings.alpha},
        "deviations": deviations,
        "trajectory": trajectory,
        "series": [{"date": days[i], "score": _num(scores[i]), "limit": _num(limit[i]), "regime": regime["regime"].iloc[i], "volatility_rank": _num(rank[i]), "ewma_return_z": _num(_return_z(vectors)[i], 2),
                    **_point(points, i), **{f"{k}_percentile": _num(percentile[k][i]) for k in values}, "triggers": triggers[i]} for i in range(start, n)],
        "sentiment": _sentiment(instrument, news, fp, dates, last),
    }
    block["alerts"] = _alerts(instrument, block, triggers, states, scores, limit, beyond_count, build_ups, days, points, u, complete, used, assessments, assess,
                              lambda rows: explain_scores(rows, feats, fp, dims, feature_set["fingerprint"], stat, ens, detector, start), ens, start)
    return block


def _return_z(vectors: pd.DataFrame) -> np.ndarray:
    column = next((c for c in ("return_1", "change_bp") if c in vectors), None)
    return vectors[column].to_numpy(dtype=float) if column else np.full(len(vectors), np.nan)


def _trajectory(u: np.ndarray, complete: np.ndarray, used: list[str], start: int) -> tuple[dict | None, dict]:
    nothing = {"reason": None, "axes": [], "region": None, "plane_share": None}
    train = u[:start][complete[:start]]
    if len(used) < 2:
        return None, {**nothing, "status": "not_available", "reason": "The map needs at least two signals that vary."}
    if len(train) < config.ADAPTIVE_MIN_HISTORY:
        return None, {**nothing, "status": "insufficient_history", "reason": f"The map needs at least {config.ADAPTIVE_MIN_HISTORY} complete earlier days; {len(train)} are available."}
    fitted = TrajectoryMap.fit(train, used)
    rows = np.flatnonzero(complete)
    projected = fitted.project(u[rows])
    points = {"position": {int(r): k for k, r in enumerate(rows)}, **projected}
    k = points["position"].get(len(u) - 1)
    return points, {"status": "ok", "reason": None, "axes": [{"label": label, "explained": round(float(e), 3)} for label, e in zip(fitted.labels, fitted.explained)],
                    "region": fitted.region(), "plane_share": None if k is None else _num(projected["plane_share"][k], 3)}


def _point(points: dict | None, i: int) -> dict:
    k = points["position"].get(i) if points else None
    return {"x": None, "y": None, "outside": False} if k is None else {"x": round(float(points["x"][k]), 3), "y": round(float(points["y"][k]), 3), "outside": bool(points["outside"][k])}


def _deviations(u, complete, used, excluded, last, values, percentile, limits, beyond, count, vae_status, vae_reason, vae_model, learning=True) -> dict:
    metrics = []
    for name, (label, note) in METRICS.items():
        status, reason = ("ok", None) if name != "vae" else (vae_status, vae_reason)
        if name == "mahalanobis" and not learning:
            status, reason = "disabled", NOT_PERMITTED
        if status == "ok" and not used:
            status, reason = "not_scored", NO_VARIATION
        if status == "ok" and np.isnan(values[name][last]):
            status = "not_scored" if not complete[last] or len(past_rows(u, complete, last)) >= config.ADAPTIVE_MIN_HISTORY else "insufficient_history"
            reason = "A signal of the latest day is missing." if status == "not_scored" else "Too few complete earlier days."
        if status == "ok" and np.isnan(limits[name][last]):
            status, reason = "insufficient_history", "Too few earlier values of this metric."
        ok = status == "ok"
        metrics.append({"name": name, "label": label, "status": status, "value": _num(values[name][last]) if ok else None, "percentile": _num(percentile[name][last], 3) if ok else None,
                        "limit": _num(limits[name][last]) if ok else None, "beyond_limit": bool(ok and beyond[name][last]), "note": note if ok or not reason else f"{note} {reason}"})
    contributions = feature_contributions(_distance_parts(u, complete, last), used) if not np.isnan(values["mahalanobis"][last]) else []
    available = [m["status"] for m in metrics]
    status = "ok" if "ok" in available else ("not_scored" if "not_scored" in available else available[0])
    return {"status": status, "beyond_count": count, "consensus_min": config.CONSENSUS_MIN, "excluded_dimensions": excluded, "metrics": metrics,
            "mahalanobis_contributions": contributions, "vae_model": vae_model}


def _distance_parts(u: np.ndarray, complete: np.ndarray, i: int) -> np.ndarray:
    return MahalanobisBaseline.fit(past_rows(u, complete, i)).contributions(u[i])


def _sentiment(instrument: dict, news: dict, fp: pd.DataFrame, dates: pd.Series, last: int) -> dict:
    def z(dim):
        return _num(fp[f"z_{dim}"].iloc[last]) if f"z_{dim}" in fp else None
    # Stored test news belongs to the fixture's own period, not to today.
    as_of = session_bounds(dates.iloc[last], instrument.get("calendar_code"))[1] if news.get("is_demo") else None
    try:
        return build_sentiment(instrument, news, z("return_1"), z("log_volume"), as_of)
    except Exception:
        logger.exception("Sentiment dynamics failed for %s", instrument["instrument_id"])
        return build_sentiment(instrument, {"status": "failed", "items": []}, z("return_1"), z("log_volume"), as_of) | {"status": "unavailable", "reason": "Sentiment dynamics could not be computed."}


def _alerts(instrument, block, triggers, states, scores, limit, beyond_count, build_ups, days, points, u, complete, used, assessments, assess, explain, ens, start) -> list[dict]:
    last = len(days) - 1
    rows = [i for i in range(last, start - 1, -1) if triggers[i]][:config.ALERTS_MAX]
    # The score is not what raised an alert that only the deviation metrics triggered: its distance is explained instead.
    distance_only = {i for i in rows if triggers[i] == ["deviation_consensus"] and complete[i] and len(past_rows(u, complete, i)) >= config.ADAPTIVE_MIN_HISTORY}
    explained = explain([i for i in rows if i not in distance_only and "attribution" not in assessments.get(i, {})])
    built = []
    for i in rows:
        assessment = assessments.get(i) or assess(i)
        attribution = (explain_distance(_distance_parts(u, complete, i), used) if i in distance_only else assessment.get("attribution") or explained[i])
        value = {"fixed_threshold": (scores[i], config.ANOMALY_THRESHOLD), "adaptive_limit": (scores[i], limit[i]), "deviation_consensus": (int(beyond_count[i]), config.CONSENSUS_MIN),
                 "escalation": ((build_ups[i] or {}).get("level"), 1.0)}
        day = {"date": days[i], "score": _num(scores[i]), "limit": _num(limit[i]), "regime": block["series"][i - start]["regime"], "state": states[i], "escalation": build_ups[i],
               "triggers": [{"name": t, "label": al.LABELS[t], "value": _num(value[t][0]), "limit": _num(value[t][1])} for t in triggers[i]]}
        path = [{"date": days[k], **_point(points, k)} for k in range(max(0, i - config.TRAJECTORY_PATH_DAYS + 1), i + 1)]
        built.append(al.build_alert(instrument, day, assessment, attribution, [p for p in path if p["x"] is not None], block["trajectory"]["region"],
                                    assessment["event_id"] if bool(ens["is_anomaly"].iloc[i]) else None, i == last))
    return built
