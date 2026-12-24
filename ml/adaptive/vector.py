"""Behaviour vector of the adaptive layer: the fingerprint's robust z-scores, with the return divided by its EWMA volatility.

The EWMA scale (RiskMetrics recursion) follows turbulence quickly, so a normal move in a turbulent market is not reported as
unusual behaviour of the asset. Everything compared with day t comes from rows before t.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from ml import config

RETURN_SOURCE = {"return_1": "log_return", "change_bp": "change_bp"}      # vector column -> series standardised by EWMA volatility
EPS = 1e-12


def ewma_volatility(r, lam: float = config.EWMA_LAMBDA, warmup: int = config.ROLLING_WINDOW) -> np.ndarray:
    """sigma_t from var_t = lam * var_{t-1} + (1 - lam) * r_t**2, started with the mean square of the first `warmup` values.
    sigma_t contains r_t, so a caller that judges day t must use sigma_{t-1}. A missing value keeps the last variance."""
    r = np.asarray(r, dtype=float)
    out, seen, var = np.full(len(r), np.nan), [], None
    for t, value in enumerate(r):
        if not np.isnan(value):
            if var is None:
                seen.append(value * value)
                if len(seen) == warmup:
                    var = float(np.mean(seen))
            else:
                var = lam * var + (1 - lam) * value * value
        if var is not None:
            out[t] = np.sqrt(var)
    return out


def ewma_standardised(r, lam: float = config.EWMA_LAMBDA) -> np.ndarray:
    """e_t = r_t / sigma_{t-1}."""
    r = np.asarray(r, dtype=float)
    sigma = np.concatenate([[np.nan], ewma_volatility(r, lam)[:-1]]) if len(r) else r
    return r / np.maximum(sigma, EPS)


def flat_dimensions(feats: pd.DataFrame, fp: pd.DataFrame, dims, position: int, ratio: float = config.MIN_SCALE_RATIO,
                    window: int = config.ADAPTIVE_WINDOW) -> list[str]:
    """Dimensions whose robust scale at `position` is degenerate: the series is almost constant, so any small move looks extreme."""
    if not 0 <= position < len(feats):
        return []
    flat = []
    for dim in dims:
        past = feats[dim].iloc[max(0, position - window):position].dropna()
        std, scale = float(past.std(ddof=0)) if len(past) else np.nan, float(fp[f"scale_{dim}"].iloc[position])
        if len(past) and not np.isnan(scale) and (std < EPS or scale < ratio * std):
            flat.append(dim)
    return flat


def build_vector(feats: pd.DataFrame, fp: pd.DataFrame, dims, start: int | None = None, lam: float = config.EWMA_LAMBDA,
                 clip: float = config.VECTOR_CLIP) -> tuple[pd.DataFrame, dict]:
    """One row per day. The dimensions to exclude are decided at `start` (first scored row) from earlier rows only, so they are the
    same for every day. A day with any missing dimension is incomplete: `meta["complete"]` is False and nothing is imputed."""
    start = len(feats) - 1 if start is None else start
    excluded = flat_dimensions(feats, fp, dims, start)
    used = [d for d in dims if d not in excluded]
    frame = pd.DataFrame({d: (ewma_standardised(feats[RETURN_SOURCE[d]], lam) if d in RETURN_SOURCE else fp[f"z_{d}"].to_numpy(dtype=float)) for d in used},
                         index=feats.index, dtype=float).clip(-clip, clip)
    complete = frame.notna().all(axis=1).to_numpy() if used else np.zeros(len(feats), dtype=bool)
    return frame, {"dimensions": used, "excluded_dimensions": excluded, "complete": complete}
