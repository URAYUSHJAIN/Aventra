"""SIMULATED order-book streams with inserted patterns, to check the indicators of ml/orderbook. Research and tests only.

The streams are artificial and simple: a hit rate here shows that a rule does what it says, not that it finds manipulation in real
markets. Every output carries `"simulation": true`. Nothing in backend/ or ml/orderbook/ imports this module.

    py -3.12 -m ml.evaluation.orderbook_simulation            # prints the hits and false positives per pattern as JSON
"""
from __future__ import annotations

import json

import numpy as np

from ml.orderbook import stream
from ml.orderbook.book import Snapshot, levels
from ml.orderbook.monitor import Session

SYMBOL = "SIMUSDT"
START_US = 1_767_225_600_000_000
MID, STEP, LEVELS = 2000.0, 0.03, 60          # 60 levels per side inside the 10 bp band
# Pattern → indicators that must fire. The others must stay silent, in particular on the ordinary look-alikes with an empty set.
PATTERNS = {
    "spoofing": {"spoofing_like"}, "layering": {"layering_like"}, "stuffing": {"quote_stuffing_like"},
    "calm": set(), "filled_quote": set(), "slow_withdrawal": set(), "two_quotes": set(), "busy_trading": set(),
}


def simulate(pattern: str, seed: int, seconds: int = 40) -> dict:
    """Raw Binance-format messages of one artificial capture with `pattern` inserted at a random time."""
    if pattern not in PATTERNS:
        raise ValueError(f"unknown pattern {pattern}")
    rng = np.random.default_rng(seed)
    prices = {"b": [round(MID - STEP / 2 - i * STEP, 3) for i in range(LEVELS)], "a": [round(MID + STEP / 2 + i * STEP, 3) for i in range(LEVELS)]}
    usual = {side: rng.lognormal(0.0, 0.5, LEVELS) for side in "ba"}
    typical = float(np.median(np.concatenate([usual["b"], usual["a"]])))
    side = str(rng.choice(["b", "a"]))
    begin = int(rng.integers(200, 240))                      # step of 100 ms; after the 15 seconds the update baseline needs
    places = rng.choice(np.arange(15, LEVELS - 5), size=4, replace=False)
    planted: dict[int, float] = {}                           # level index → extra size
    trades_at: dict[int, tuple[int, float]] = {}             # step → (level index, size)
    if pattern in {"spoofing", "filled_quote", "slow_withdrawal"}:
        size, hold = 15 * typical, int(rng.integers(10, 60)) if pattern != "slow_withdrawal" else 130
        planted = {int(places[0]): size}
        if pattern == "filled_quote":
            trades_at[begin + hold] = (int(places[0]), size)
    elif pattern in {"layering", "two_quotes"}:
        hold = int(rng.integers(10, 60))
        planted = {int(i): 5 * typical for i in places[:4 if pattern == "layering" else 2]}
    else:
        hold = 40
    messages, update_id = [], 1000

    def send(kind: str, data: dict) -> None:
        messages.append(json.dumps({"stream": f"{SYMBOL.lower()}@{kind}", "data": {**data, "s": SYMBOL}}))

    def trade(time_us: int, hit: str, index: int, size: float) -> None:
        send("trade", {"e": "trade", "E": time_us, "T": time_us, "p": f"{prices[hit][index]:.3f}", "q": f"{size:.6f}", "m": hit == "b"})

    for step in range(seconds * 10 + 11):
        now = START_US + step * 100_000
        burst = begin <= step < begin + hold and pattern in {"stuffing", "busy_trading"}
        changes = {"b": {}, "a": {}}
        for _ in range(rng.poisson(60 if burst else 5) + 1):
            s, i = str(rng.choice(["b", "a"])), int(rng.integers(1, LEVELS))       # the best level never disappears
            if s == side and i in planted and begin <= step <= begin + hold:
                continue
            changes[s][i] = 0.0 if rng.random() < 0.1 else usual[s][i] * float(rng.lognormal(0.0, 0.2))
        for i, extra in planted.items():
            if step == begin:
                changes[side][i] = usual[side][i] + extra
            elif step == begin + hold:
                changes[side][i] = usual[side][i]
        for _ in range(rng.poisson(6 if burst and pattern == "busy_trading" else 0.6)):
            trade(now - 50_000, str(rng.choice(["b", "a"])), 0, float(rng.lognormal(-2.0, 0.5)))
        if step in trades_at:
            trade(now - 20_000, side, *trades_at[step])
        count = sum(len(rows) for rows in changes.values())
        send("depth@100ms", {"e": "depthUpdate", "E": now, "U": update_id + 1, "u": update_id + count,
                             **{s: [[f"{prices[s][i]:.3f}", f"{q:.6f}"] for i, q in changes[s].items()] for s in "ba"}})
        update_id += count
    snapshot = {"lastUpdateId": 1000, **{key: [[f"{p:.3f}", f"{q:.6f}"] for p, q in zip(prices[s], usual[s])] for s, key in (("b", "bids"), ("a", "asks"))}}
    return {"simulation": True, "pattern": pattern, "seed": seed, "seconds": seconds, "inserted_at_second": begin / 10 if pattern != "calm" else None,
            "snapshot": snapshot, "messages": messages}


def replay(simulated: dict) -> dict:
    """Run a simulated stream through the same code as a live capture."""
    book, session = simulated["snapshot"], Session("binance", SYMBOL, simulated["seconds"])
    session.load(Snapshot(levels(book["bids"]), levels(book["asks"]), book["lastUpdateId"], stream.config.ORDERBOOK_SNAPSHOT_LEVELS))
    for raw in simulated["messages"]:
        session.feed(session.decode(raw))
    return {"simulation": True, "pattern": simulated["pattern"], "seed": simulated["seed"], "series": session.series,
            "summary": session.summary(), "indicators": session.indicators()}


def evaluate(seeds=range(50)) -> dict:
    """Per pattern: streams in which the expected indicator fired, and streams in which any other indicator fired."""
    rows = {}
    for pattern, expected in PATTERNS.items():
        hits = false = 0
        for seed in seeds:
            seen = {i["name"] for i in replay(simulate(pattern, seed))["indicators"] if i["state"] == "pattern_seen"}
            hits += bool(expected) and expected <= seen
            false += bool(seen - expected)
        rows[pattern] = {"streams": len(seeds), "hits": hits if expected else None, "false_positives": false}
    return {"simulation": True, "note": "Artificial streams: this checks the rules, not real markets.", "patterns": rows}


if __name__ == "__main__":
    print(json.dumps(evaluate(), indent=2))
