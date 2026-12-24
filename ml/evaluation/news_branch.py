"""EXP-06: the news branch (experiments/PROTOCOL.md §4).

    py -3.12 -m ml.evaluation.news_branch labelled     # FinBERT on labelled financial tweets it was not fine-tuned on
    py -3.12 -m ml.evaluation.news_branch timing       # CoinDesk headlines against unusual market days (Bitcoin, Ether)

`labelled`: zeroshot/twitter-financial-news-sentiment, validation file (MIT licence), revision pinned below.
`timing`: maryamfakhari/crypto-news-coindesk-2020-2025 (CC BY-NC 4.0, academic use), linked to the two assets by the production
entity linker. Unusual market days come from an as-of run: in blocks of 250 days, models are fitted on earlier days only and
the 2 % alarm threshold comes from the block before. News-count surprise uses the fingerprint's robust baseline (previous 120 days).
The reference distribution shifts the news series against the market series by at least 30 days, which keeps its autocorrelation.
Both files live in data/external/ and are not committed. Timing says nothing about causes.
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import sys
import time
from datetime import datetime, timezone

import numpy as np
import pandas as pd
from sklearn.metrics import accuracy_score, confusion_matrix, precision_recall_fscore_support

from ml import config
from ml.evaluation import controlled, research_data
from ml.evaluation.controlled import FROZEN_SETTINGS, frozen_settings_hash
from ml.evaluation.controlled_report import BUDGET, Instrument
from ml.fingerprint.baseline import rolling_robust_baseline
from ml.news.entity import link_entities
from ml.news.finbert import get_news_analysis_service
from ml.temporal.escalation import alarm_threshold

EXTERNAL = config.DATA_DIR / "external"
TWEETS, TWEETS_SHA256 = EXTERNAL / "twitter_financial_news" / "sent_valid.csv", "31ea8274c98b52212daa68f2fb962811bf1913c1efe51b99765c8e2311806de6"
TWEET_LABELS = {0: "negative", 1: "positive", 2: "neutral"}            # Bearish, Bullish, Neutral
LABELS = ["positive", "negative", "neutral"]
HEADLINES = EXTERNAL / "coindesk_headlines" / "coindesk.csv"
ASSETS = {"CRYPTO:CB-BTC-USD": {"strong": ["Bitcoin", "BTC"], "weak": [], "exclude": ["Bitcoin Cash", "Bitcoin SV", "Bitcoin Gold"]},
          "CRYPTO:CB-ETH-USD": {"strong": ["Ethereum", "Ether", "ETH"], "weak": [], "exclude": ["Ethereum Classic"]}}
FIRST, LAST = "2020-01-01", "2024-12-31"
BLOCK, MIN_SHIFT = config.SCORING_WINDOW, 30
ARCHIVE_TIMEZONE = "Asia/Tehran"


# --- labelled tweets --------------------------------------------------------------------------------------
def labelled() -> dict:
    digest = hashlib.sha256(TWEETS.read_bytes()).hexdigest()
    if digest != TWEETS_SHA256:
        raise SystemExit(f"checksum mismatch for {TWEETS.name}: {digest}")
    rows = pd.read_csv(TWEETS)
    truth = rows["label"].map(TWEET_LABELS).tolist()
    service = get_news_analysis_service()
    started = time.perf_counter()
    predicted = [r["label"] for r in service.analyze_many(rows["text"].tolist())]
    seconds = time.perf_counter() - started
    precision, recall, f1, support = precision_recall_fscore_support(truth, predicted, labels=LABELS, zero_division=0)
    majority = max(set(truth), key=truth.count)
    rng = np.random.default_rng(config.RANDOM_SEED)
    t, p = np.array(truth), np.array(predicted)
    draws = [precision_recall_fscore_support(t[i], p[i], labels=LABELS, average="macro", zero_division=0)[2] for i in rng.integers(0, len(t), (1000, len(t)))]
    return {"dataset": "zeroshot/twitter-financial-news-sentiment, sent_valid.csv (MIT)", "sha256": digest, "n": len(rows), "model": "ProsusAI/finBERT (local weights)", "model_version": service.model_version,
            "accuracy": accuracy_score(truth, predicted), "macro_f1": float(np.mean(f1)), "macro_f1_95": [float(np.quantile(draws, q)) for q in (0.025, 0.975)],
            "per_class": {label: {"precision": float(a), "recall": float(b), "f1": float(c), "support": int(n)} for label, a, b, c, n in zip(LABELS, precision, recall, f1, support)},
            "majority_baseline": {"label": majority, "accuracy": truth.count(majority) / len(truth), "macro_f1": float(precision_recall_fscore_support(truth, [majority] * len(truth), labels=LABELS, average="macro", zero_division=0)[2])},
            "confusion_matrix": {"labels": LABELS, "rows_true_cols_pred": confusion_matrix(truth, predicted, labels=LABELS).tolist()}, "seconds_cpu": round(seconds, 1),
            "note": "Tweets differ from the news sentences FinBERT was fine-tuned on; their labels describe market direction (bearish/bullish), which is close to but not the same as sentiment."}


# --- headlines against unusual market days -------------------------------------------------------------------
def market_days(iid: str, settings: dict) -> pd.DataFrame:
    """Per day: return, calibrated-ensemble alarm of an as-of run in blocks of 250 days. Models and thresholds use earlier days only.
    `escalation` (level relative to its own 1 % limit) is only used in the illustration."""
    bars = research_data.load_bars(iid, study_window=False)
    bars = bars[bars["timestamp"] <= pd.Timestamp(LAST, tz="UTC") + pd.Timedelta(hours=23)].reset_index(drop=True)
    benchmark = None if iid == "CRYPTO:CB-BTC-USD" else research_data.load_bars("CRYPTO:CB-BTC-USD", study_window=False)
    if benchmark is not None:
        benchmark = benchmark[benchmark["timestamp"] <= bars["timestamp"].iloc[-1]].reset_index(drop=True)
    first = int((bars["timestamp"] >= pd.Timestamp(FIRST, tz="UTC")).to_numpy().argmax())
    frames, previous = [], None
    for start in range(first - BLOCK, len(bars), BLOCK):
        end = min(start + BLOCK, len(bars))
        ctx = controlled.build_context(iid, "crypto", bars.iloc[:end].reset_index(drop=True), None if benchmark is None else benchmark[benchmark["timestamp"] <= bars["timestamp"].iloc[end - 1]], start, end, include_lstm=False)
        ins = Instrument({"instrument_id": iid, "asset_class": "crypto", "dims": ctx.dims, "clean": controlled.clean_scores(ctx, start, end), "events": pd.DataFrame(), "start": start, "end": end, "train_end": start})
        score, build_up = ins.static("ensemble_calibrated", ins.clean_rows, settings), ins.accumulated(settings["escalation"], "z_")
        if previous is not None:
            limit, level_limit = alarm_threshold(previous[0], BUDGET), alarm_threshold(previous[1], BUDGET / 2)
            rows = ctx.feats.iloc[start:end]
            frames.append(pd.DataFrame({"date": rows["trading_date"].to_numpy(), "close": rows["close"].to_numpy(), "return": rows["return_1"].to_numpy(), "score": score, "threshold": limit, "unusual": score >= limit, "escalation": build_up / level_limit}))
        previous = (score, build_up)
    out = pd.concat(frames, ignore_index=True)
    out["date"] = pd.to_datetime(out["date"]).dt.strftime("%Y-%m-%d")
    return out.set_index("date")


def load_headlines() -> tuple[pd.DataFrame, dict]:
    """One row per (asset, headline): publication day in UTC and the asset it was linked to.

    The archive stores Tehran local time: the first headlines on five events with a known minute match only after conversion
    (for example the SEC order of 2024-01-10, 20:44 UTC). It also adds publishers over the years, so only publishers with
    headlines in every quarter are used; otherwise growth of the feed would look like news surprise."""
    raw = pd.read_csv(HEADLINES, usecols=["published_on", "title", "source"]).dropna()
    when = pd.to_datetime(raw["published_on"]).dt.tz_localize(ARCHIVE_TIMEZONE, ambiguous="NaT", nonexistent="NaT").dt.tz_convert("UTC")
    frame = pd.DataFrame({"title": raw["title"].map(html.unescape).str.strip(), "source": raw["source"], "when": when, "date": when.dt.strftime("%Y-%m-%d")}).dropna()
    frame = frame[(frame["title"] != "") & frame["date"].between(FIRST, LAST)]
    quarters = frame.groupby("source")["when"].agg(lambda t: t.dt.tz_localize(None).dt.to_period("Q").nunique())
    panel = sorted(quarters[quarters == len(pd.period_range(FIRST, LAST, freq="Q"))].index)
    info = {"archive_headlines": int(len(frame)), "archive_publishers": int(frame["source"].nunique()), "panel_publishers": panel}
    frame = frame[frame["source"].isin(panel)].drop_duplicates(["title", "date"]).drop(columns="when")
    frame["instrument_id"] = [[link["instrument_id"] for link in link_entities(t, candidates=list(ASSETS), profiles=ASSETS)] for t in frame["title"]]
    return frame.explode("instrument_id").dropna(subset=["instrument_id"]).reset_index(drop=True), info


def surprise(counts: np.ndarray) -> np.ndarray:
    """Robust z-score of log(1 + count) against the previous 120 days (same baseline as the fingerprint)."""
    return rolling_robust_baseline(np.log1p(counts.astype(float)))["z"]


def shifted_statistic(values: np.ndarray, statistic, min_shift: int = MIN_SHIFT) -> np.ndarray:
    """Statistic for every circular shift of the news series of at least `min_shift` days in either direction."""
    return np.array([statistic(np.roll(values, s)) for s in range(min_shift, len(values) - min_shift + 1)])


def p_upper(observed: float, reference: np.ndarray) -> float:
    return float((1 + (reference >= observed - 1e-12).sum()) / (1 + len(reference)))


def asset_result(market: pd.DataFrame, news: pd.DataFrame) -> dict:
    count = news.groupby("date").size().reindex(market.index).fillna(0).to_numpy()
    z, unusual = surprise(count), market["unusual"].to_numpy()
    ready = ~np.isnan(z)                                                    # the first 60 days have no news baseline
    z, unusual = z[ready], unusual[ready]
    gap = lambda x: float(x[unusual].mean() - x[~unusual].mean())   # noqa: E731
    gaps = shifted_statistic(z, gap)
    return {"days": int(len(z)), "unusual_days": int(unusual.sum()), "headlines": int(count.sum()), "median_headlines_per_day": float(np.median(count)),
            "surprise_unusual": float(z[unusual].mean()), "surprise_other": float(z[~unusual].mean()), "surprise_gap": gap(z), "surprise_gap_shifted_mean": float(gaps.mean()), "surprise_p": p_upper(gap(z), gaps),
            "share_unusual_with_surprise_above_2": float((z[unusual] > 2).mean()), "share_other_with_surprise_above_2": float((z[~unusual] > 2).mean()), "shifts": int(len(gaps))}


def timing() -> dict:
    settings = json.loads(FROZEN_SETTINGS.read_text(encoding="utf-8"))
    news, info = load_headlines()
    out = {"dataset": "maryamfakhari/crypto-news-coindesk-2020-2025 (CC BY-NC 4.0; CoinDesk Data through the CryptoCompare API)", "sha256": hashlib.sha256(HEADLINES.read_bytes()).hexdigest(), "first": FIRST, "last": LAST, **info,
           "archive_timezone": ARCHIVE_TIMEZONE, "linked_headlines": int(len(news)),
           "frozen_settings_sha256": frozen_settings_hash(), "assets": {}}
    for iid in ASSETS:
        market = market_days(iid, settings).loc[FIRST:LAST]
        linked = news[news["instrument_id"] == iid]
        out["assets"][iid] = asset_result(market, linked)
        if iid == "CRYPTO:CB-BTC-USD":                                         # illustration fixed in the protocol: Bitcoin, November 2022
            count = linked.groupby("date").size().reindex(market.index).fillna(0)
            z = pd.Series(surprise(count.to_numpy()), index=market.index)
            out["illustration"] = [{"date": d, "close": float(market.loc[d, "close"]), "return": round(float(market.loc[d, "return"]), 5), "score": round(float(market.loc[d, "score"]), 4), "threshold": round(float(market.loc[d, "threshold"]), 4),
                                    "unusual": bool(market.loc[d, "unusual"]), "escalation": round(float(market.loc[d, "escalation"]), 4), "headlines": int(count[d]),
                                    "surprise": round(float(z[d]), 3)} for d in market.loc["2022-11-01":"2022-11-30"].index]
    return out


def markdown(stage: str, r: dict) -> str:
    lines = [f"# EXP-06 news branch: {stage}", "", f"Generated {r['generated_at']} by `{r['command']}`. Protocol: experiments/PROTOCOL.md §4.", ""]
    if stage == "labelled":
        lines += [f"Dataset: {r['dataset']}, {r['n']} texts, sha256 `{r['sha256'][:16]}`. Model: {r['model']}.", "", f"Accuracy **{r['accuracy']:.4f}**, macro-F1 **{r['macro_f1']:.4f}** (95 % bootstrap {r['macro_f1_95'][0]:.3f} to {r['macro_f1_95'][1]:.3f}). "
                  f"Always answering \"{r['majority_baseline']['label']}\": accuracy {r['majority_baseline']['accuracy']:.4f}, macro-F1 {r['majority_baseline']['macro_f1']:.4f}.", "", "| Class | Precision | Recall | F1 | Support |", "|---|---|---|---|---|"]
        lines += [f"| {k} | {v['precision']:.4f} | {v['recall']:.4f} | {v['f1']:.4f} | {v['support']} |" for k, v in r["per_class"].items()]
        return "\n".join(lines + ["", r["note"]]) + "\n"
    lines += [f"Dataset: {r['dataset']}, {r['first']} to {r['last']}. {len(r['panel_publishers'])} of {r['archive_publishers']} publishers have headlines in every quarter and are used: {r['linked_headlines']} headlines linked to the two assets.", "",
              "Surprise: robust z-score of log(1 + headlines) against the previous 120 days. Reference: all time shifts of the news series by at least 30 days.", "",
              "| Asset | Days | Unusual days | Headlines | Surprise, unusual days | Surprise, other days | Gap | Shifted mean | p | Surprise > 2, unusual days | Surprise > 2, other days |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    lines += [f"| {iid} | {a['days']} | {a['unusual_days']} | {a['headlines']} | {a['surprise_unusual']:.2f} | {a['surprise_other']:.2f} | {a['surprise_gap']:.2f} | {a['surprise_gap_shifted_mean']:.2f} | {a['surprise_p']:.2g} | {a['share_unusual_with_surprise_above_2']:.0%} | {a['share_other_with_surprise_above_2']:.0%} |" for iid, a in r["assets"].items()]
    lines += ["", "Illustration fixed in advance: Bitcoin, November 2022.", "", "| Date | Return | Score | Unusual | Escalation | Headlines | Surprise |", "|---|---|---|---|---|---|---|"]
    lines += [f"| {d['date']} | {d['return']:+.2%} | {d['score']:.2f} | {'yes' if d['unusual'] else ''} | {d['escalation']:.2f} | {d['headlines']} | {d['surprise']:+.1f} |" for d in r["illustration"]]
    return "\n".join(lines + ["", "Timing does not show that news caused a move or the reverse. Two assets, one aggregated English-language feed."]) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("stage", choices=("labelled", "timing"))
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    result = {"experiment_id": f"EXP-06_news_{args.stage}", "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "command": f"py -3.12 -m ml.evaluation.news_branch {args.stage}", **(labelled() if args.stage == "labelled" else timing())}
    config.EXPERIMENT_DIR.mkdir(parents=True, exist_ok=True)
    (config.EXPERIMENT_DIR / f"{result['experiment_id']}.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    text = markdown(args.stage, result)
    (config.EXPERIMENT_DIR / f"{result['experiment_id']}.md").write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
