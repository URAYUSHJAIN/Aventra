"""What drove the score: exact Shapley values of the deployed ensemble score over groups of behaviour signals.

A coalition S keeps today's values of the groups in S and neutralises the others: their fingerprint and statistical deviation scores
become 0 and their Isolation Forest inputs the training median. The value of S is then computed with the production functions, so the
contributions plus the base add up to the displayed score. With at most 8 groups all coalitions are evaluated; nothing is sampled.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from ml import config
from ml.anomaly.ensemble import combine
from ml.anomaly.explain import LABELS
from ml.fingerprint.baseline import deviation_score

GROUPS = {
    "return": ("Price return", ("return_1", "log_return", "return_5")),
    "volume": ("Trading volume", ("log_volume", "volume_ratio")),
    "volatility": ("20-period volatility", ("volatility_20", "volatility_bp_20")),
    "range": ("Intraday range", ("range_pct",)),
    "gap": ("Opening gap", ("gap_pct",)),
    "relative": ("Return vs benchmark", ("relative_return",)),
    "trend": ("Trend and momentum", ("ma20_distance", "rsi_14", "drawdown", "level_distance_bp")),
    "rate_move": ("Yield change", ("change_bp", "change_5_bp")),
}
GROUP_OF = {column: group for group, (_, columns) in GROUPS.items() for column in columns}
TOLERANCE = 1e-6


def coalitions(m: int) -> np.ndarray:
    """All 2^m subsets as rows; row index = bit mask."""
    return (np.arange(2 ** m)[:, None] >> np.arange(m)) & 1 == 1


def shapley_values(values: np.ndarray, m: int) -> np.ndarray:
    """Exact Shapley values from v(S) for every bit mask S. values: (2^m, …)."""
    masks = np.arange(2 ** m)
    sizes = coalitions(m).sum(axis=1)
    weight = np.array([math.factorial(k) * math.factorial(m - k - 1) / math.factorial(m) for k in range(m)])
    phi = np.empty((m, *np.shape(values)[1:]))
    for j in range(m):
        without = masks[(masks >> j) & 1 == 0]
        phi[j] = np.tensordot(weight[sizes[without]], values[without | (1 << j)] - values[without], axes=1)
    return phi


def percentages(values) -> list[float]:
    """Shares of the absolute contributions with one decimal that total exactly 100.0 (largest-remainder rounding)."""
    size = np.abs(np.asarray(values, dtype=float))
    if not size.sum() > 0:
        return [0.0] * len(size)
    exact = size / size.sum() * 1000
    tenths = np.floor(exact).astype(int)
    for i in np.argsort(-(exact - tenths), kind="stable")[:1000 - int(tenths.sum())]:
        tenths[i] += 1
    return [int(t) / 10 for t in tenths]


def ranked(names: list[str], labels: list[str], values, key: str = "group") -> list[dict]:
    """Contributions by size. A contribution of exactly zero is left out: it neither raises nor lowers the score."""
    kept = [i for i in np.argsort(-np.abs(np.asarray(values, dtype=float)), kind="stable") if abs(values[i]) > 1e-9]
    return [{key: names[i], "label": labels[i], "value": round(float(values[i]), 4), "percent": p, "effect": "raises" if values[i] > 0 else "lowers"}
            for i, p in zip(kept, percentages([values[i] for i in kept]))]


def empty(status: str, reason: str, score=None, base=None, explains: str = "ensemble_score") -> dict:
    return {"status": status, "explains": explains, "score": score, "base": base, "sum_of_contributions": None, "contributions": [], "method": None, "reason": reason}


def explain_scores(rows, feats: pd.DataFrame, fp: pd.DataFrame, dims, weights: dict, stat: pd.DataFrame, ens: pd.DataFrame, detector, start: int) -> dict[int, dict]:
    """Attribution of the ensemble score for each row position. All coalitions of all rows are scored in one detector call."""
    rows = list(dict.fromkeys(int(i) for i in rows))
    stat_columns = [c for c in stat.columns if c.startswith("stat_z_")]
    detector_columns = list(detector.feature_columns) if detector is not None else []
    used = [*dims, *(c[len("stat_z_"):] for c in stat_columns), *detector_columns]
    groups = [g for g in GROUPS if any(GROUP_OF[c] == g for c in used)]
    masks, m = coalitions(len(groups)), len(groups)
    member = {c: masks[:, groups.index(GROUP_OF[c])] for c in used}
    size, scored = len(masks), [i for i in rows if not np.isnan(ens["anomaly_score"].iloc[i])]

    forest: dict[int, np.ndarray] = {}
    with_forest = [i for i in scored if detector is not None and not np.isnan(ens["_if"].iloc[i])]
    if with_forest:
        median = feats[detector_columns].iloc[:start].median()
        blocks = [np.column_stack([np.where(member[c], feats[c].iloc[i], median[c]) for c in detector_columns]) for i in with_forest]
        flat = detector.score(pd.DataFrame(np.vstack(blocks), columns=detector_columns))
        forest = {i: flat[k * size:(k + 1) * size] for k, i in enumerate(with_forest)}

    out = {}
    for i in rows:
        if i not in scored:
            out[i] = empty("not_scored", "This day has no anomaly score, so there is nothing to explain.")
            continue
        missing = np.full(size, np.nan)
        deviations = np.array([deviation_score(stat[c].iloc[i]) for c in stat_columns], dtype=float)
        statistical = (np.max([np.where(member[c[len("stat_z_"):]], np.nan_to_num(d), 0.0) for c, d in zip(stat_columns, deviations)], axis=0)
                       if not np.isnan(stat["statistical_score"].iloc[i]) else missing)
        available = [d for d in dims if not np.isnan(fp[f"score_{d}"].iloc[i])]
        fingerprint = (sum(np.where(member[d], weights[d] * fp[f"score_{d}"].iloc[i], 0.0) for d in available) / sum(weights[d] for d in available)
                       if not np.isnan(fp["fingerprint_score"].iloc[i]) else missing)
        values = combine(pd.DataFrame({"statistical": statistical, "fingerprint": fingerprint, "isolation_forest": forest.get(i, missing)}))["anomaly_score"].to_numpy()
        out[i] = _view(float(ens["anomaly_score"].iloc[i]), values, groups, m)
    return out


def _view(score: float, values: np.ndarray, groups: list[str], m: int) -> dict:
    base, phi = float(values[0]), shapley_values(values, m)
    if not abs(base + phi.sum() - score) < TOLERANCE:
        return empty("failed", "The contributions did not add up to the displayed score, so they are not shown.", round(score, 4))
    if score - base < config.ATTRIBUTION_MIN_SCORE:
        return empty("nothing_to_attribute", "The score is at its baseline: no signal raised it.", round(score, 4), round(base, 4))
    return {"status": "ok", "explains": "ensemble_score", "score": round(score, 4), "base": round(base, 4), "sum_of_contributions": round(float(phi.sum()), 4),
            "contributions": ranked(groups, [GROUPS[g][0] for g in groups], phi),
            "method": f"exact Shapley values over {m} behaviour groups; background = training median", "reason": None}


def explain_distance(contributions: np.ndarray, dims: list[str]) -> dict:
    """Attribution of a squared Mahalanobis distance (its contributions are exact by construction and the base is 0)."""
    total = float(np.sum(contributions))
    return {"status": "ok", "explains": "mahalanobis_sq", "score": round(total, 4), "base": 0.0, "sum_of_contributions": round(total, 4),
            "contributions": ranked(list(dims), [LABELS.get(d, d) for d in dims], contributions),
            "method": f"exact decomposition of the squared Mahalanobis distance over {len(dims)} signals; background = the asset's normal centre", "reason": None}


def feature_contributions(contributions: np.ndarray, dims: list[str]) -> list[dict]:
    return ranked(list(dims), [LABELS.get(d, d) for d in dims], contributions, key="feature")
