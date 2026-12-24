"""Trajectory map: the behaviour vector projected on two fixed axes (PCA fitted on the days before the scoring window)."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ml import config

SHORT = {"return_1": "return", "log_volume": "volume", "volatility_20": "20-period volatility", "range_pct": "range", "gap_pct": "opening gap",
         "relative_return": "return vs benchmark", "drawdown": "drawdown", "ma20_distance": "distance from mean", "change_bp": "yield change",
         "volatility_bp_20": "yield volatility", "level_distance_bp": "yield vs mean"}


@dataclass
class TrajectoryMap:
    mean: np.ndarray
    axes: np.ndarray            # 2 x d, unit rows
    spread: np.ndarray          # standard deviation of the training days along each axis
    radius: float               # `share` quantile of the standardised radius of the training days
    explained: np.ndarray
    labels: list[str]
    share: float

    @classmethod
    def fit(cls, train: np.ndarray, dims: list[str], share: float = config.TRAJECTORY_REGION, clip: float = config.BASELINE_CLIP) -> "TrajectoryMap":
        x = np.clip(train, -clip, clip)
        mean = x.mean(axis=0)
        _, singular, vt = np.linalg.svd(x - mean, full_matrices=False)
        axes = vt[:2].copy()
        for axis in axes:                                   # fixed sign: the largest loading of each axis is positive
            axis *= 1.0 if axis[np.abs(axis).argmax()] >= 0 else -1.0
        points = (x - mean) @ axes.T
        spread = np.maximum(points.std(axis=0), 1e-9)
        labels = [" + ".join(SHORT.get(dims[i], dims[i]) for i in np.argsort(-np.abs(axis), kind="stable")[:2]) for axis in axes]
        return cls(mean, axes, spread, float(np.quantile(np.linalg.norm(points / spread, axis=1), share)), (singular ** 2 / max((singular ** 2).sum(), 1e-12))[:2],
                   [label[0].upper() + label[1:] for label in labels], share)

    def project(self, u: np.ndarray) -> dict[str, np.ndarray]:
        """x, y, outside (beyond the normal region) and plane_share: the share of the squared deviation that the map can show."""
        centred = np.asarray(u, dtype=float) - self.mean
        points = centred @ self.axes.T
        total = (centred ** 2).sum(axis=1)
        return {"x": points[:, 0], "y": points[:, 1], "outside": np.linalg.norm(points / self.spread, axis=1) > self.radius,
                "plane_share": np.where(total > 0, (points ** 2).sum(axis=1) / np.where(total > 0, total, 1.0), np.nan)}

    def region(self) -> dict:
        rx, ry = self.radius * self.spread
        return {"cx": 0.0, "cy": 0.0, "rx": round(float(rx), 4), "ry": round(float(ry), 4), "share": self.share}
