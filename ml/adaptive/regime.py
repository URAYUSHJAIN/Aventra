"""Volatility regime of the asset itself, optionally moved by a macroeconomic stress index.

The rank uses the 20-observation volatility known at the end of the previous day, so a shock cannot widen its own limit.
Macro input: the ECB Composite Indicator of Systemic Stress (CISS). It is a stress index, not an implied-volatility index such as VIX.
"""
from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout

import numpy as np
import pandas as pd

from ml import config
from ml.adaptive.limits import share_below, trailing_rank

logger = logging.getLogger(__name__)
_macro_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="ciss")
MACRO_FIELDS = ("source", "name", "date", "value", "rank", "attribution", "reason")


def regime_position(rank):
    """-1 (calmest) … 0 (normal) … +1 (most turbulent)."""
    return np.interp(rank, [0.0, config.REGIME_CALM, config.REGIME_TURBULENT, 1.0], [-1.0, 0.0, 0.0, 1.0])


def regime_label(rank) -> str:
    if rank is None or np.isnan(rank):
        return "unknown"
    return "calm" if rank < config.REGIME_CALM else "turbulent" if rank >= config.REGIME_TURBULENT else "normal"


def regime_frame(feats: pd.DataFrame, macro_positions=None, macro_weight: float = config.MACRO_WEIGHT, window: int = config.ADAPTIVE_WINDOW,
                 min_history: int = config.ADAPTIVE_MIN_HISTORY) -> pd.DataFrame:
    """Per row: volatility (of the previous day), its rank, the regime label and the position used by the limit (0 when unknown)."""
    column = "volatility_bp_20" if feats["volatility_20"].isna().all() else "volatility_20"
    v = feats[column].shift(1).to_numpy(dtype=float)
    rank = trailing_rank(v, window, min_history)
    position = np.where(np.isnan(rank), 0.0, regime_position(np.nan_to_num(rank, nan=0.5)))
    if macro_positions is not None and macro_weight:
        position = np.clip(position + macro_weight * np.nan_to_num(np.asarray(macro_positions, dtype=float)), -1.0, 1.0)
    observations = pd.Series(v).shift(1).notna().rolling(window, min_periods=1).sum().to_numpy()
    return pd.DataFrame({"volatility": v, "volatility_rank": rank, "position": position, "regime": [regime_label(r) for r in rank],
                         "observations": np.nan_to_num(observations).astype(int)})


# --- macro stress index -------------------------------------------------------------------------------------------------
def macro_at(series: pd.Series, day, lag_days: int = config.MACRO_LAG_DAYS, max_age_days: int = config.MACRO_MAX_AGE_DAYS,
             window: int = config.ADAPTIVE_WINDOW, min_history: int = config.ADAPTIVE_MIN_HISTORY) -> dict | None:
    """Newest index value that was public on `day` (dated at least `lag_days` earlier) and its rank among the values before it.
    None when that value is more than `max_age_days` older than `day`. series: values indexed by ascending naive dates."""
    day = pd.Timestamp(day)
    position = int(series.index.searchsorted(day - pd.Timedelta(days=lag_days), side="right")) - 1
    if position < 0 or (day - series.index[position]).days > max_age_days:
        return None
    history = series.iloc[max(0, position - window):position].to_numpy(dtype=float)
    value = float(series.iloc[position])
    return {"date": series.index[position].strftime("%Y-%m-%d"), "value": value, "rank": share_below(history, value) if len(history) >= min_history else None}


def macro_positions(series: pd.Series, days) -> np.ndarray:
    found = [macro_at(series, day) for day in days]
    return np.array([float(regime_position(m["rank"])) if m and m["rank"] is not None else np.nan for m in found])


def request_macro(instrument: dict):
    """Start loading the index and return a function that delivers (values or None, description). It never raises, and it waits at most
    MACRO_WAIT_SECONDS after this call: without the index the asset's own regime is used alone."""
    empty = {**{k: None for k in MACRO_FIELDS}, "used_in_limit": False}
    if instrument["instrument_id"].startswith("TEST:"):
        return lambda: (None, {**empty, "status": "not_available", "reason": "The synthetic test instrument has no macroeconomic context."})
    if not config.macro_enabled():
        return lambda: (None, {**empty, "status": "disabled", "reason": "The macroeconomic stress index is switched off (AVENTRA_MACRO=0)."})
    from ml.providers.reference_rates import CISS_ATTRIBUTION, fetch_ciss
    area, region = ("US", "US") if instrument.get("country") == "US" else ("U2", "euro area")
    future, deadline = _macro_pool.submit(fetch_ciss, area), time.monotonic() + config.MACRO_WAIT_SECONDS

    def collect() -> tuple[pd.Series | None, dict]:
        try:
            series = future.result(timeout=max(0.0, deadline - time.monotonic()))
        except FutureTimeout:
            return None, {**empty, "status": "unavailable", "reason": "The ECB service did not answer in time; the index is used from the next analysis on."}
        except Exception as error:      # context only: no failure of this source may affect the analysis
            logger.warning("ECB CISS unavailable: %s", error)
            return None, {**empty, "status": "unavailable", "reason": "The ECB stress index could not be loaded."}
        return series, {**empty, "status": "ok", "source": "ecb_ciss", "name": f"ECB Composite Indicator of Systemic Stress ({region})", "attribution": CISS_ATTRIBUTION}
    return collect


def macro_view(series: pd.Series | None, info: dict, day) -> dict:
    if series is None:
        return info
    found = macro_at(series, day)
    if found is None:
        return {**{k: None for k in MACRO_FIELDS}, "used_in_limit": False, "status": "unavailable", "reason": "The newest published value is too old for this day."}
    return {**info, **found, "value": round(found["value"], 6), "rank": None if found["rank"] is None else round(found["rank"], 4),
            "used_in_limit": bool(config.MACRO_WEIGHT) and found["rank"] is not None}
