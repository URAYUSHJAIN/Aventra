"""Frozen, rule-based research sample for EXP-04 … EXP-07 (experiments/PROTOCOL.md).

    py -3.12 -m ml.evaluation.research_data            # build the snapshot (network, keyless providers only)
    py -3.12 -m ml.evaluation.research_data --show     # print the manifest of the stored snapshot

Instruments are chosen by rules fixed in the protocol, never by inspecting results:
  crypto       the N highest CoinGecko-ranked Coinbase Exchange USD pairs, without stable or asset-backed tokens
  forex        USD against every ECB reference currency that has no formal peg
  mutual_fund  a seeded random draw from the AMFI "Direct … Growth" schemes
Only series that are complete over the study window are kept; every rejected candidate is listed with its reason.
Series come through the normal provider router and validation. They are written once to data/external/ (git-ignored)
with a SHA-1 of the observations, so that all experiments read identical data.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import sys
from datetime import datetime, timezone

import numpy as np
import pandas as pd
from sqlalchemy import select

from ml import config
from ml.data import db, migrate, store
from ml.data.market_data import capability_profile
from ml.data.validation import MarketDataError, validate_series
from ml.instruments import ids
from ml.providers import registry

logger = logging.getLogger(__name__)
SNAPSHOT_DIR = config.DATA_DIR / "external" / "research_snapshot"
CUTOFF = pd.Timestamp("2026-12-11", tz="UTC")          # last completed day when the protocol was written
STUDY_START = pd.Timestamp("2021-12-12", tz="UTC")     # five years, as in EXP-03
LONG_START = {"crypto": "2017-08-17", "forex": "2005-01-01", "mutual_fund": "2013-01-01"}   # longer history for the documented-event test
N_CRYPTO, N_FUNDS = 20, 30
SAMPLE_SEED = 42
EDGE_DAYS = 10                                          # a complete series starts/ends within this many days of the window
MIN_ROWS = {"crypto": 1800, "forex": 1200, "mutual_fund": 1150}
EXCLUDED_CRYPTO = {"USDT", "USDC", "USDS", "USDE", "RLUSD", "USD1", "TUSD", "BFUSD", "FDUSD", "U", "DAI", "USDP", "PYUSD", "GUSD", "PAX", "GYEN", "EURC", "EUR",
                   "PAXG", "XAUT", "WBTC", "WBETH", "CBBTC", "CBETH", "LSETH", "MSOL", "JITOSOL", "WETH"}   # stable, fiat, gold-backed, wrapped or staked duplicates
PEGGED_FX = {"HKD": "USD linked exchange rate system", "DKK": "ERM II peg to the euro"}
EVENT_INSTRUMENTS = ("CRYPTO:CB-BTC-USD", "CRYPTO:CB-ETH-USD", "FX:USDCHF", "FX:USDGBP", "FX:USDJPY", "FX:USDINR", "FX:USDTRY", "MF-IN:120716")


def _rows(asset_class: str) -> list[dict]:
    with db.get_engine().connect() as conn:
        return [dict(r) for r in conn.execute(select(db.instruments).where(db.instruments.c.asset_class == asset_class)).mappings()]


def crypto_candidates() -> list[str]:
    rows = [r for r in _rows("crypto") if r["exchange"] == "COINBASE" and r.get("popularity") is not None]
    rows = [r for r in rows if ids.crypto_base(r["instrument_id"]) not in EXCLUDED_CRYPTO]
    return [r["instrument_id"] for r in sorted(rows, key=lambda r: (r["popularity"], r["instrument_id"]))]   # popularity is a rank: lower = larger


def forex_candidates() -> list[str]:
    return sorted(r["instrument_id"] for r in _rows("forex") if r["instrument_id"].startswith("FX:USD") and r["instrument_id"][-3:] not in PEGGED_FX)


def fund_candidates() -> list[str]:
    def eligible(name: str) -> bool:
        lowered = name.lower()
        return "direct" in lowered and "growth" in lowered and not any(word in lowered for word in ("idcw", "dividend", "bonus", "segregated"))
    pool = sorted(r["instrument_id"] for r in _rows("mutual_fund") if r.get("status") == "listed" and eligible(r["name"]))
    return [pool[i] for i in np.random.default_rng(SAMPLE_SEED).permutation(len(pool))]


def _fetch(iid: str) -> tuple[pd.DataFrame, dict, dict]:
    instrument = store.get_instrument(iid)
    if instrument is None:
        raise LookupError(f"{iid} is not in the Instrument Master; run ml.instruments.sync first")
    profile = capability_profile(instrument)
    series, attempts = registry.fetch_history(instrument, pd.Timestamp(LONG_START[instrument["asset_class"]]).date())
    bars, report = validate_series(series.frame, iid, profile)
    bars = bars[bars["timestamp"] <= CUTOFF].reset_index(drop=True)     # the in-progress day is never used
    info = {"instrument_id": iid, "name": instrument["name"], "asset_class": instrument["asset_class"], "provider": series.provider,
            "provider_symbol": series.provider_symbol, "attempts": attempts, "profile": profile,
            "removed": {k: report[k] for k in ("duplicates_removed", "invalid_rows_removed", "holiday_placeholders_removed")}}
    return bars, info, report


def incomplete_reason(bars: pd.DataFrame, asset_class: str) -> str | None:
    window = bars[bars["timestamp"] >= STUDY_START]
    if window.empty or (window["timestamp"].iloc[0] - STUDY_START).days > EDGE_DAYS:
        return "starts after the study window opens"
    if (CUTOFF - window["timestamp"].iloc[-1]).days > EDGE_DAYS:
        return "ends before the study window closes"
    if len(window) < MIN_ROWS[asset_class]:
        return f"only {len(window)} observations in the study window"
    if window["close"].pct_change().abs().max() == 0:
        return "constant series"
    return None


def _digest(bars: pd.DataFrame) -> str:
    stamp = bars["timestamp"].astype("int64").to_numpy().tobytes()
    return hashlib.sha1(stamp + bars[["open", "high", "low", "close", "volume"]].to_numpy(dtype=float).tobytes()).hexdigest()[:16]


def _path(iid: str):
    return SNAPSHOT_DIR / f"{iid.replace(':', '__')}.csv.gz"


def build() -> dict:
    migrate.upgrade()
    SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
    manifest = {"created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "cutoff": str(CUTOFF.date()), "study_start": str(STUDY_START.date()),
                "sample_seed": SAMPLE_SEED, "instruments": {}, "rejected": {}, "sample": {}}

    def keep(iid: str, bars: pd.DataFrame, info: dict) -> None:
        bars[["timestamp", "open", "high", "low", "close", "volume"]].to_csv(_path(iid), index=False)
        window = bars[bars["timestamp"] >= STUDY_START]
        manifest["instruments"][iid] = {**info, "rows_total": len(bars), "rows_study": len(window), "first": str(bars["timestamp"].iloc[0].date()),
                                        "last": str(bars["timestamp"].iloc[-1].date()), "sha1": _digest(bars)}

    def save() -> None:          # after every asset class, so an interrupted build never leaves files without a manifest
        (SNAPSHOT_DIR / "manifest.json").write_text(json.dumps(manifest, indent=2, default=str), encoding="utf-8")

    for asset_class, candidates, target in (("crypto", crypto_candidates(), N_CRYPTO), ("forex", forex_candidates(), None), ("mutual_fund", fund_candidates(), N_FUNDS)):
        chosen: list[str] = []
        for iid in candidates:
            if target is not None and len(chosen) == target:
                break
            try:
                bars, info, _ = _fetch(iid)
            except (registry.DataUnavailable, MarketDataError, LookupError) as error:
                manifest["rejected"][iid] = f"no usable data: {str(error)[:120]}"
                logger.warning("%s rejected: %s %s", iid, error, getattr(error, "attempts", ""))
                continue
            reason = incomplete_reason(bars, asset_class)
            if reason:
                manifest["rejected"][iid] = reason
                continue
            keep(iid, bars, info)
            chosen.append(iid)
            logger.info("%s %d: %s (%d rows)", asset_class, len(chosen), iid, len(bars))
        manifest["sample"][asset_class] = chosen
        save()
        if target is not None and len(chosen) < target:
            raise RuntimeError(f"only {len(chosen)} of {target} {asset_class} series are complete; the sample rule cannot be met")
    for iid in EVENT_INSTRUMENTS:        # documented-event test: fixed instruments, long history
        if iid not in manifest["instruments"]:
            bars, info, _ = _fetch(iid)
            keep(iid, bars, info)
    manifest["event_instruments"] = list(EVENT_INSTRUMENTS)
    save()
    return manifest


def load_manifest() -> dict:
    return json.loads((SNAPSHOT_DIR / "manifest.json").read_text(encoding="utf-8"))


def load_bars(iid: str, study_window: bool = True) -> pd.DataFrame:
    bars = pd.read_csv(_path(iid), float_precision="round_trip")
    bars["timestamp"] = pd.to_datetime(bars["timestamp"], utc=True)
    if _digest(bars) != load_manifest()["instruments"][iid]["sha1"]:
        raise ValueError(f"Snapshot of {iid} does not match its manifest hash.")
    return bars[bars["timestamp"] >= STUDY_START].reset_index(drop=True) if study_window else bars


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--show", action="store_true")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    manifest = load_manifest() if args.show else build()
    sys.stdout.reconfigure(encoding="utf-8")
    for asset_class, chosen in manifest["sample"].items():
        print(f"{asset_class}: {len(chosen)}")
        for iid in chosen:
            m = manifest["instruments"][iid]
            print(f"  {iid:22s} {m['rows_study']:5d} study rows, {m['rows_total']:5d} total, {m['first']} → {m['last']}  {m['sha1']}  {m['name'][:60]}")
    print(f"rejected: {len(manifest['rejected'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
