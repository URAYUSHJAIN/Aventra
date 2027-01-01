"""Price correction for bonus issues, splits and demergers.

A 1:1 bonus halves the quoted price overnight although no holder lost anything. Without a correction every detector sees a 50 % fall.
Prices before the ex-date are multiplied by the factor (volumes divided by it), so returns are comparable across the date.

Treatments:
  adjusted      the exchange published a factor and the price stepped with it
  not_adjusted  a factor was published but the price did not step: the prices are left as reported
  estimated     a demerger or similar act without a published factor: the overnight gap is removed and the day is not scored, because
                the gap mixes the act with the day's real news and nobody can separate them afterwards
  none          a dividend or another act that changes the price little; it is only shown as context
"""
from __future__ import annotations

import math
import re

import pandas as pd

UNKNOWN_FACTOR = re.compile(r"demerger|arrangement|amalgamation|capital reduction|reduction of capital|consolidation", re.IGNORECASE)
PRICES = ["open", "high", "low", "close"]


def _factor(action: dict) -> float:
    try:
        value = float(action.get("adjustmentFactor", 1.0))
    except (TypeError, ValueError):
        return 1.0
    return value if math.isfinite(value) and value > 0 else 1.0


def _text(purpose: str, treatment: str, factor: float | None) -> str:
    start = f"Ex-date of a corporate action reported by NSE: {purpose}."
    return start + {
        "adjusted": f" Earlier prices were multiplied by {factor:g} and earlier volumes divided by it, so the price step itself is not treated as unusual." if factor else "",
        "not_adjusted": " NSE lists an adjustment factor, but the price did not step with it, so the prices were left as reported.",
        "estimated": " NSE publishes no adjustment factor for it. The overnight price gap was removed and this day is not scored, because the effect of the action cannot be separated from the market move.",
        "none": " Prices were not adjusted for it.",
    }[treatment]


def adjust_for_actions(frame: pd.DataFrame, actions: list[dict]) -> tuple[pd.DataFrame, list[dict]]:
    """frame: `date` (ascending, unique), open, high, low, close, volume as quoted. Returns (corrected copy, actions with their treatment)."""
    out = frame.copy()
    out[PRICES + ["volume"]] = out[PRICES + ["volume"]].astype(float)
    dates, items = frame["date"], []
    for action in sorted(actions, key=lambda a: str(a.get("exDate"))):
        ex_date = pd.to_datetime(action.get("exDate"), errors="coerce")
        later = dates[dates >= ex_date] if not pd.isna(ex_date) else dates.iloc[:0]
        if later.empty or later.index[0] == 0:
            continue      # outside the loaded history
        i = int(later.index[0])
        purpose, factor = str(action.get("purpose") or action.get("actionType") or "corporate action").strip(), _factor(action)
        opened = frame["open"].iloc[i] if pd.notna(frame["open"].iloc[i]) and frame["open"].iloc[i] > 0 else frame["close"].iloc[i]
        step = float(opened) / float(frame["close"].iloc[i - 1])      # as quoted: one act per date in practice
        treatment, applied = "none", None
        if not math.isclose(factor, 1.0):
            # The quoted step must be closer to the factor than to "no change".
            stepped = step > 0 and abs(math.log(step) - math.log(factor)) < abs(math.log(step))
            treatment, applied = ("adjusted", factor) if stepped else ("not_adjusted", None)
        elif UNKNOWN_FACTOR.search(purpose) and step > 0 and math.isfinite(step):
            treatment, applied = "estimated", step
        if applied is not None:
            before = out.index < i
            out.loc[before, PRICES] *= applied
            if treatment == "adjusted":
                out.loc[before, "volume"] /= applied
        items.append({"date": dates.iloc[i].strftime("%Y-%m-%d"), "type": str(action.get("actionType") or "OTHER").lower(), "purpose": purpose, "treatment": treatment,
                      "factor": None if applied is None else round(applied, 6), "description": _text(purpose, treatment, applied)})
    return out, items
