"""Instrument search for the API: Instrument Master results plus what the current configuration can do with each one.

`availability` and `recommended` come from the provider registry's capability and credential checks and from the database;
no provider is called.
"""
from __future__ import annotations

from ml.data import store
from ml.instruments import master
from ml.providers import registry


def _availability(rows: list[dict]) -> dict[str, str]:
    """ready: a covering provider is usable; needs_key: every covering provider misses a required key; unknown: otherwise
    (no covering provider is known without asking one)."""
    mappings = store.provider_mappings([row["instrument_id"] for row in rows])
    out = {}
    for row in rows:
        states = [p.available() for p, _, _ in registry.candidates({**row, "providers": mappings.get(row["instrument_id"], [])})]
        if any(ok for ok, _ in states):
            out[row["instrument_id"]] = "ready"
        elif states and all(reason == "missing_credentials" for _, reason in states):
            out[row["instrument_id"]] = "needs_key"
        else:
            out[row["instrument_id"]] = "unknown"
    return out


def _recommend(items: list[dict]) -> str | None:
    """Recommendation rule (first page only, at most one):
    1. The query must name an asset: the top result is an exact ID, symbol, name or alias match (match_rank <= 1).
    2. Candidates are the exact matches of the top result's asset class that are "ready".
    3. Richest data first (OHLC with volume, then OHLC, then close only), then one with a stored analysis, then list order.
    """
    if not items or items[0]["match_rank"] > 1:
        return None
    matches = [i for i in items if i["match_rank"] <= 1 and i["asset_class"] == items[0]["asset_class"] and i["availability"] == "ready"]
    if not matches:
        return None
    analysed = store.instruments_with_runs([i["instrument_id"] for i in matches])

    def score(item: dict) -> tuple[int, bool]:
        capabilities = item.get("capabilities") or {}
        richness = 0 if not capabilities.get("has_ohlc") else 2 if capabilities.get("has_volume") else 1
        return richness, item["instrument_id"] in analysed

    return max(matches, key=score)["instrument_id"]     # max() keeps the first of equals


def search(query: str, *, cursor: str | None = None, **filters) -> dict:
    availability: dict[str, str] = {}

    def ready(rows: list[dict]) -> set[str]:
        availability.update(_availability(rows))
        return {iid for iid, state in availability.items() if state == "ready"}

    result = master.search(query, cursor=cursor, ready=ready, **filters)
    items = result["items"]
    for item in items:
        item["availability"] = availability[item["instrument_id"]]
    best = None if cursor else _recommend(items)
    for item in items:
        item["recommended"] = item["instrument_id"] == best
    return result
