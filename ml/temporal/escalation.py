"""Temporal escalation: is unusual behaviour building up over several observations, and since when?

The ensemble scores one observation at a time, so several moderately unusual days in a row can stay below its
threshold. This module accumulates the behavioural fingerprint's robust z-scores per channel (price up, price down,
price swings, volume, range, return against the benchmark). For channel c with standardised value x:

  CUSUM (Page, 1954):  S_t = min(cap, max(0, S_{t-1} + min(x_t, clip) - k))
  EWMA:                S_t = (1 - k)·S_{t-1} + k·min(x_t, clip)

One extreme day adds at most `clip - k`, so a single spike does not count as escalation. Each channel is divided by
a high quantile of its own past values, and the largest ratio is the escalation statistic. An alert is raised when it
reaches a limit that was exceeded on at most `alert_rate` of the days before the scoring window.

The estimated start of the build-up is the day after the driving channel was last at zero. Only past and current
observations are used. The score describes accumulated deviation; it does not predict what happens next.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from ml import config

# channel: (fingerprint dimension, direction: +1 above / -1 below / 0 either side, signal group, label)
CHANNELS = {
    "price_up": ("return_1", 1, "price", "rising prices"),
    "price_down": ("return_1", -1, "price", "falling prices"),
    "price_swings": ("return_1", 0, "volatility", "large price swings"),
    "volume_up": ("log_volume", 1, "volume", "high trading volume"),
    "range_up": ("range_pct", 1, "volatility", "wide intraday ranges"),
    "relative_up": ("relative_return", 1, "price", "outperformance against the benchmark"),
    "relative_down": ("relative_return", -1, "price", "underperformance against the benchmark"),
    "rate_up": ("change_bp", 1, "rate", "rising yields"),
    "rate_down": ("change_bp", -1, "rate", "falling yields"),
    "rate_swings": ("change_bp", 0, "rate", "large yield changes"),
}
MIN_FIT_ROWS = 60
EPS = 1e-9


def available_channels(z: pd.DataFrame, allowed: list[str] | None = None, prefix: str = "z_") -> list[str]:
    """Channels whose z-score column exists and contains data (a close-only series has no volume or range channel)."""
    return [n for n in (allowed or CHANNELS) if f"{prefix}{CHANNELS[n][0]}" in z.columns and z[f"{prefix}{CHANNELS[n][0]}"].notna().any()]


def channel_matrix(z: pd.DataFrame, names: list[str], prefix: str = "z_") -> np.ndarray:
    """Directional channel values, one column per name; a missing z-score stays missing."""
    columns = []
    for name in names:
        dim, direction, _, _ = CHANNELS[name]
        values = z[f"{prefix}{dim}"].to_numpy(dtype=float) if f"{prefix}{dim}" in z.columns else np.full(len(z), np.nan)
        columns.append(np.abs(values) if direction == 0 else direction * values)
    return np.column_stack(columns) if columns else np.empty((len(z), 0))


def accumulate(x: np.ndarray, start: np.ndarray, k: float, cap: float, method: str = "cusum") -> np.ndarray:
    """Path of the accumulated statistic. x: (time, …); start: state before the first row. Missing values hold the state."""
    state, out = np.array(start, dtype=float), np.empty(x.shape)
    for t in range(len(x)):
        step = np.where(np.isnan(x[t]), 0.0, x[t])
        moved = np.clip(state + step - k, 0.0, cap) if method == "cusum" else (1 - k) * state + k * step
        state = np.where(np.isnan(x[t]), state, moved)
        out[t] = state
    return out


@dataclass
class EscalationMonitor:
    k: float = config.ESCALATION_REFERENCE
    clip: float = config.ESCALATION_CLIP
    cap: float = config.ESCALATION_CAP
    alert_rate: float = config.ESCALATION_ALERT_RATE
    method: str = config.ESCALATION_METHOD
    channels: list[str] | None = None
    prefix: str = "z_"
    names: list[str] = field(default_factory=list)
    center: np.ndarray | None = None
    spread: np.ndarray | None = None
    scale: np.ndarray | None = None
    limit: float = float("nan")
    n_fit: int = 0

    def _standardise(self, z: pd.DataFrame) -> np.ndarray:
        x = np.clip(channel_matrix(z, self.names, self.prefix), -self.clip, self.clip)
        return np.minimum((x - self.center) / self.spread, self.clip)

    def fit(self, z_past: pd.DataFrame) -> "EscalationMonitor":
        """Learn channel centres, spreads, scales and the alert limit from past rows only."""
        self.names = available_channels(z_past, self.channels, self.prefix)
        x = channel_matrix(z_past, self.names, self.prefix)
        rows = ~np.isnan(x).all(axis=1) if x.shape[1] else np.zeros(len(z_past), dtype=bool)
        self.n_fit = int(rows.sum())
        if self.n_fit < MIN_FIT_ROWS:
            raise ValueError(f"escalation needs at least {MIN_FIT_ROWS} past rows with fingerprint z-scores; got {self.n_fit}")
        clipped = np.clip(x, -self.clip, self.clip)
        self.center, self.spread = np.nanmean(clipped, axis=0), np.maximum(np.nanstd(clipped, axis=0), EPS)
        path = self.path(z_past)[rows]
        self.scale = np.maximum(np.quantile(path, 0.99, axis=0), EPS)
        self.limit = alarm_threshold((path / self.scale).max(axis=1), self.alert_rate)
        return self

    def path(self, z: pd.DataFrame, start: np.ndarray | None = None) -> np.ndarray:
        x = self._standardise(z)
        return accumulate(x, np.zeros(x.shape[1]) if start is None else start, self.k, self.cap, self.method)

    def run(self, z: pd.DataFrame) -> pd.DataFrame:
        """Per row: statistic, level (1 = alert), driving channel and the row position where its build-up started."""
        path = self.path(z)
        ratio = path / self.scale
        driver = ratio.argmax(axis=1)
        out = pd.DataFrame(index=z.index)
        out["position"] = np.arange(len(z))
        out["statistic"] = ratio.max(axis=1)
        out["level"] = out["statistic"] / self.limit
        out["driver"] = [self.names[i] for i in driver]
        out["onset"] = [onset_position(path[:, i], t) for t, i in enumerate(driver)]
        out.loc[np.isnan(channel_matrix(z, self.names, self.prefix)).all(axis=1), ["statistic", "level"]] = np.nan
        return out


def alarm_threshold(scores: np.ndarray, rate: float) -> float:
    """Lowest threshold that at most `rate` of the given (past, clean) scores reach. Used for every detector in the evaluation."""
    ordered = np.sort(scores[~np.isnan(scores)])[::-1]
    allowed = int(np.floor(rate * len(ordered)))
    return float(np.nextafter(ordered[min(allowed, len(ordered) - 1)], np.inf))


def onset_position(path: np.ndarray, t: int) -> int:
    """First row of the current build-up: the row after the statistic was last at (or below) zero."""
    zeros = np.flatnonzero(path[:t + 1] <= EPS)
    return int(zeros[-1]) + 1 if len(zeros) and zeros[-1] < t else (t if len(zeros) else 0)


def stage(level: float | None) -> str:
    if level is None or np.isnan(level):
        return "insufficient_history"
    return "alert" if level >= 1 else ("building" if level >= config.ESCALATION_BUILDING else "quiet")


def describe(row, dates) -> dict:
    """API view of one row of `run()`."""
    level = None if np.isnan(row["level"]) else round(float(row["level"]), 4)
    position, onset = int(row["position"]), int(row["onset"])
    state = stage(level)
    if state == "building" and position == onset:          # one unusual day is not a build-up; the daily ensemble reports it
        state = "quiet"
    active = state in {"building", "alert"}
    label = CHANNELS[row["driver"]][3]
    started = pd.Timestamp(dates[onset]).strftime("%Y-%m-%d")
    days = position - onset + 1
    return {
        "level": level, "stage": state, "driver": row["driver"] if active else None, "driver_label": label if active else None,
        "signal_group": CHANNELS[row["driver"]][2] if active else None, "started": started if active else None, "observations": days if active else None,
        "explanation": (f"Build-up of {label} over {days} observation{'s' if days != 1 else ''} since {started}; escalation level {level:.2f} (alert at 1.00)."
                        if active else "No build-up of unusual behaviour over several observations."),
    }


__all__ = ["CHANNELS", "EscalationMonitor", "accumulate", "alarm_threshold", "available_channels", "channel_matrix", "describe", "onset_position", "stage"]
