"""Adaptive limit: a trailing, past-only conformal quantile, scaled by the volatility regime.

    L_t = min(cap, max(floor, next float above Q_t * (1 + gain * a_t)))

Q_t is the conformal (1 - alpha) quantile of the previous `window` scores and a_t in [-1, 1] the position of the volatility regime
(regime.py). alpha is a target, not a guarantee: financial days are not exchangeable.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd

from ml import config


@dataclass(frozen=True)
class LimitSettings:
    alpha: float = config.LIMIT_ALPHA
    gain: float = config.LIMIT_REGIME_GAIN
    floor: float = config.LIMIT_FLOOR
    cap: float = config.LIMIT_CAP
    window: int = config.ADAPTIVE_WINDOW
    min_history: int = config.ADAPTIVE_MIN_HISTORY


def past_values(x: np.ndarray, t: int, window: int) -> np.ndarray:
    """Non-missing values of the `window` rows before t."""
    h = x[max(0, t - window):t]
    return h[~np.isnan(h)]


def conformal_quantile(history, alpha: float) -> float:
    """The k-th smallest value with k = ceil((n + 1)(1 - alpha)), at most n."""
    ordered = np.sort(np.asarray(history, dtype=float))
    k = min(math.ceil(round((len(ordered) + 1) * (1 - alpha), 9)), len(ordered))      # round: (n + 1)(1 - alpha) may exceed an integer by 1e-14
    return float(ordered[k - 1])


def share_below(history: np.ndarray, value: float) -> float:
    """Share of the history below the value; ties count half."""
    return float((history < value).mean() + 0.5 * (history == value).mean())


def trailing_rank(values, window: int = config.ADAPTIVE_WINDOW, min_history: int = config.ADAPTIVE_MIN_HISTORY, first: int = 0) -> np.ndarray:
    """Rank of each value among the previous `window` values (NaN with fewer than `min_history`)."""
    x = np.asarray(values, dtype=float)
    out = np.full(len(x), np.nan)
    for t in range(first, len(x)):
        if not np.isnan(x[t]):
            h = past_values(x, t, window)
            if len(h) >= min_history:
                out[t] = share_below(h, x[t])
    return out


def limit_from_quantile(q: float, position: float, s: LimitSettings) -> float:
    a = 0.0 if position is None or np.isnan(position) else position
    return min(s.cap, max(s.floor, float(np.nextafter(q * (1 + s.gain * a), np.inf))))


def adaptive_limits(scores, positions=None, settings: LimitSettings | None = None, first: int = 0) -> pd.DataFrame:
    """Per row: `limit`, `base_quantile` and `observations`, from earlier rows only. A row reaches its limit when score >= limit."""
    s, x = settings or LimitSettings(), np.asarray(scores, dtype=float)
    a = np.zeros(len(x)) if positions is None else np.asarray(positions, dtype=float)
    limit, quantile, count = np.full(len(x), np.nan), np.full(len(x), np.nan), np.zeros(len(x), dtype=int)
    for t in range(first, len(x)):
        h = past_values(x, t, s.window)
        count[t] = len(h)
        if len(h) >= s.min_history:
            quantile[t] = conformal_quantile(h, s.alpha)
            limit[t] = limit_from_quantile(quantile[t], a[t], s)
    return pd.DataFrame({"limit": limit, "base_quantile": quantile, "observations": count})
