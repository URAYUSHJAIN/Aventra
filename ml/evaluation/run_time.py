"""EXP-07: run time of the whole pipeline per stage (experiments/PROTOCOL.md §5).

    py -3.12 -m ml.evaluation.run_time [--repeats 7]

Calls run_intelligence (nothing is persisted) for one instrument per asset class. The first call of each instrument may download
data and fit the Isolation Forest; it is reported separately. The other calls use stored data and the saved model, as a repeated
analysis does. News needs a provider key; without one the stage returns "unavailable" and its time is not a measurement of FinBERT.
"""
from __future__ import annotations

import argparse
import json
import platform
import statistics
import sys
from datetime import datetime, timezone

from ml import config
from ml.pipelines.intelligence import run_intelligence

INSTRUMENTS = {"crypto": "CRYPTO:CB-BTC-USD", "forex": "FX:USDINR", "mutual_fund": "MF-IN:120716"}
EXPERIMENT_ID = "EXP-07_run_time"


def processor() -> str:
    if platform.system() == "Windows":
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
            return str(winreg.QueryValueEx(key, "ProcessorNameString")[0]).strip()
    return platform.processor()


def measure(iid: str, repeats: int) -> dict:
    results = [run_intelligence(iid, persist=False) for _ in range(repeats + 1)]
    first, rest = results[0]["timings_ms"], [r["timings_ms"] for r in results[1:]]
    return {"instrument_id": iid, "observations": results[0]["validation"].get("rows_out") or len(results[0]["market"]["series"]), "events_assessed": len(results[-1]["events"]) + 1, "news_status": results[-1]["news"]["status"],
            "first_call_ms": first, "median_ms": {stage: round(statistics.median(t[stage] for t in rest), 1) for stage in rest[0]}, "max_total_ms": max(t["total"] for t in rest)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--repeats", type=int, default=7)
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    import os
    result = {"experiment_id": EXPERIMENT_ID, "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "command": f"py -3.12 -m ml.evaluation.run_time --repeats {args.repeats}",
              "hardware": {"processor": processor(), "logical_cores": os.cpu_count(), "system": f"{platform.system()} {platform.release()}", "python": platform.python_version(), "gpu": "not used"}, "repeats": args.repeats,
              "classes": {cls: measure(iid, args.repeats) for cls, iid in INSTRUMENTS.items()}}
    (config.EXPERIMENT_DIR / f"{EXPERIMENT_ID}.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    stages = list(next(iter(result["classes"].values()))["median_ms"])
    lines = [f"# {EXPERIMENT_ID}", "", f"Generated {result['generated_at']} by `{result['command']}` on {result['hardware']['processor']} ({result['hardware']['logical_cores']} logical cores, no GPU). Median of {args.repeats} repeated calls in milliseconds.", "",
             "| Class | Instrument | " + " | ".join(stages) + " | first call, total | news |", "|---|---|" + "---|" * (len(stages) + 2)]
    lines += [f"| {cls} | {r['instrument_id']} | " + " | ".join(f"{r['median_ms'][s]:.0f}" for s in stages) + f" | {r['first_call_ms']['total']:.0f} | {r['news_status']} |" for cls, r in result["classes"].items()]
    text = "\n".join(lines) + "\n"
    (config.EXPERIMENT_DIR / f"{EXPERIMENT_ID}.md").write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
