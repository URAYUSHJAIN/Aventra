"""Deviation of one day's behaviour vector from the asset's own past, in three views: distance, mix and reconstruction error."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from sklearn.covariance import LedoitWolf

from ml import config


@dataclass
class MahalanobisBaseline:
    """Centre and shrunk covariance (Ledoit-Wolf) of past vectors."""
    center: np.ndarray
    precision: np.ndarray

    @classmethod
    def fit(cls, history: np.ndarray, clip: float = config.BASELINE_CLIP) -> "MahalanobisBaseline":
        model = LedoitWolf().fit(np.clip(history, -clip, clip))
        return cls(model.location_, model.precision_)

    def contributions(self, u: np.ndarray) -> np.ndarray:
        """phi_i = (u - mu)_i * [S^-1 (u - mu)]_i. They sum to the squared distance (its Shapley values with the background at mu)."""
        d = np.asarray(u, dtype=float) - self.center
        return d * (self.precision @ d)

    def distance(self, u: np.ndarray) -> float:
        return float(np.sqrt(max(self.contributions(u).sum(), 0.0)))


def cosine_dissimilarity(u: np.ndarray, history: np.ndarray) -> float:
    """1 - cos(|u|, mean |u| of the past). Magnitudes are compared because the centred fingerprint itself is the zero vector."""
    a, b = np.abs(np.asarray(u, dtype=float)), np.abs(history).mean(axis=0)
    norm = float(np.linalg.norm(a) * np.linalg.norm(b))
    return float(1.0 - a @ b / norm) if norm > 0 else float("nan")


def past_rows(u: np.ndarray, complete: np.ndarray, t: int, window: int = config.ADAPTIVE_WINDOW) -> np.ndarray:
    """The last `window` complete vectors before row t."""
    rows = np.flatnonzero(complete[:t])[-window:]
    return u[rows]


def deviation_paths(u: np.ndarray, complete: np.ndarray, first: int = 0, window: int = config.ADAPTIVE_WINDOW,
                    min_history: int = config.ADAPTIVE_MIN_HISTORY, learning: bool = True) -> tuple[np.ndarray, np.ndarray]:
    """(Mahalanobis distance, cosine dissimilarity) per row from `first` on; NaN for incomplete rows or too little history.
    learning=False leaves the distance out, because its covariance is a fitted model."""
    distance, cosine = np.full(len(u), np.nan), np.full(len(u), np.nan)
    for t in np.flatnonzero(complete):
        if t < first:
            continue
        history = past_rows(u, complete, t, window)
        if len(history) >= min_history:
            if learning:
                distance[t] = MahalanobisBaseline.fit(history).distance(u[t])
            cosine[t] = cosine_dissimilarity(u[t], np.clip(history, -config.BASELINE_CLIP, config.BASELINE_CLIP))
    return distance, cosine
