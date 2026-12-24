# Evaluation protocol for EXP-04 to EXP-08

Written on 2026-12-12, before any detector was scored on the research snapshot; §7 (EXP-08) was added on 2026-12-24. Changes made later are listed under *Deviations* with their reason.
What was already known at that time: the EXP-03 results (one seed, 13 instruments, partly the same assets on another venue). EXP-03 showed that the default ensemble is not the best detector on crypto and misses most single-day volume and range spikes. The design below was chosen with that knowledge.

## 1. Data

Frozen by `ml/evaluation/research_data.py` (rules, seed, rejected candidates and a SHA-1 per series are in the snapshot manifest).

| Class | Rule | Source | Fields |
|---|---|---|---|
| Crypto (20) | highest CoinGecko-ranked Coinbase Exchange USD pairs with a complete five-year history; no stable, wrapped, staked or asset-backed tokens | Coinbase Exchange | OHLCV, 24/7 |
| Forex (27) | USD against every ECB reference currency without a formal peg | Frankfurter (ECB reference rates) | close |
| Mutual funds (30) | seeded random draw (seed 42) from the AMFI "Direct … Growth" schemes with a complete history | mfapi.in (AMFI NAV) | close (NAV) |

Study window: 2021-12-12 to 2026-12-11. Longer histories are used only for EXP-05. The sample contains only instruments that still exist today (survivorship bias).

Chronological split per instrument: 70 % train, 15 % validation, 15 % test. Nothing is shuffled across time.

## 2. EXP-04: controlled anomalies in real series

One anomaly is inserted per copy of the real series, so anomalies never influence each other. For every instrument, anomaly type and segment (validation, test) 40 onset days are drawn at random (seed 42 + instrument index). σ is the standard deviation of the instrument's clean training returns.

| Family | Type | Change (scale 1) | Classes |
|---|---|---|---|
| Single day | `price_jump_up`, `price_jump_down` | return ±5σ, level stays shifted | all |
| | `volume_spike` | volume ×4 | crypto |
| | `range_spike` | intraday range ×3 | crypto |
| | `combined` | return −4σ and volume ×3 | crypto |
| Several days | `drift_up`, `drift_down` | ±1.25σ added on 5 consecutive days | all |
| | `volume_buildup` | volume ×1.4, 1.8, 2.2, 2.6, 3.0 | crypto |
| | `run_up_reversal` | +2σ on 3 days, then −5σ (crypto: volume ×1.5, 2, 3, 3) | all |
| | `volatility_regime` | returns (and range) ×2.5 for 8 days | all |

Scale factors 0.5, 0.75 and 1.5 are run for a sensitivity curve. Scale 1 is the primary analysis.

Normal days are the days of the same segment in the **unmodified** series. Real series contain genuine unusual days, so false-alarm rates are upper bounds.

Detectors:

| ID | Detector |
|---|---|
| `statistical` | largest absolute z-score against the previous 20 observations |
| `isolation_forest`, `lof`, `lstm_ae` | fitted on the clean training segment only; raw (unclipped) scores, so no ties are forced on the baselines |
| `fingerprint` | robust deviation from the instrument's adaptive 120-observation baseline (production aggregation: mean) |
| `ensemble_default` | production weights 0.35 / 0.35 / 0.30 |
| `ensemble_calibrated` | weights over statistical, fingerprint, Isolation Forest and LOF (grid step 0.1) and fingerprint aggregation (mean, mean of top two, max), chosen per asset class on **validation** data by mean PR-AUC on the single-day family |
| `escalation` | accumulates moderate fingerprint deviations over several days |
| `cusum_rolling_z` | the same accumulation on ordinary 20-day z-scores (ablation: is the fingerprint baseline needed?) |
| `two_channel` | alarm if `ensemble_calibrated` or `escalation` raises one; each channel gets half of the alarm budget |
| `two_channel_rolling_z` | the same with `cusum_rolling_z` (ablation) |

The accumulation statistic (CUSUM or EWMA), its reference value, memory and channels may be revised on **validation** data only. The final version is frozen together with the ensemble weights in `experiments/results/EXP-04_frozen_settings.json` before the test stage is run. The test stage refuses to run without this file and stores its hash.

Alarm rule: a day is an alarm if its score is at or above the instrument's threshold. The threshold is the lowest value that flags at most 2 % of the clean validation days (1 % + 1 % for the two-channel detectors). It is applied unchanged to the test segment.

Metrics on the test segment:
- single-day family: PR-AUC (primary; anomalies re-weighted to 10 per 274 normal days), ROC-AUC, recall, precision and F1 at the alarm threshold;
- several-day family: event recall (primary; at least one alarm inside the event), detection delay, and the chance level (share of clean blocks of the same length that contain an alarm);
- both: realised false-alarm rate on clean test days, and recall at exactly 2 % false alarms (threshold-transfer check);
- explanations (crypto, single-day): does the top-ranked dimension belong to the changed signal group (price, volume, volatility)? Compared with Isolation Forest occlusion attributions, ordinary z-scores and chance;
- escalation: group of the driving channel, and distance between estimated and true onset.

Statistics: metrics are averaged per instrument first; instruments are the unit of analysis. 95 % intervals by bootstrap over instruments (10,000 resamples). Paired comparisons by two-sided Wilcoxon signed-rank tests with Holm correction inside each table.

Hypotheses:
- **H1** `ensemble_calibrated` has a higher single-day PR-AUC than `ensemble_default` and than each single detector.
- **H2** `two_channel` has a higher event recall on several-day anomalies than `ensemble_calibrated` at the same alarm budget.
- **H3** fingerprint explanations name the changed signal group more often than Isolation Forest occlusion.

## 3. EXP-05: documented events

41 dated public events (`data/reference/known_events.json`): a complete census of Japanese yen interventions (10 episodes), 23 policy, political or corporate acts and 8 market-shock days. For each event the pipeline is run as of that date: up to five years of history, detectors fitted only on rows before the last 250 observations, class weights and module settings from EXP-04. Thresholds: 2 % of the 250 observations before the event, leaving out the five observations immediately before it. A hit is an alarm on the first observation on or after the event date or on the next one. The chance of a hit is each event's own two-day alarm rate in the pre-event window; the total is tested with the Poisson-binomial distribution (one-sided). Groups are reported separately.

- **H4** the detectors hit more events than their own alarm rate explains.
- Secondary: escalation alarms in the five observations *before* an event, against the same chance calculation.

## 4. EXP-06: news branch

- FinBERT (production code path) on a labelled out-of-domain sample (`zeroshot/twitter-financial-news-sentiment`, validation file, MIT licence): accuracy, macro-F1, per-class F1, majority baseline.
- Timing: CoinDesk headlines 2020 to 2024 linked to Bitcoin and Ether by the production entity linker, compared with unusual market days from a rolling as-of run. Measures: news-count surprise on unusual against other days, and agreement between the sign of the headline sentiment and the sign of the return. Reference distribution: circular time shifts of the news series (at least 30 days), which keep its autocorrelation.
- Illustration fixed in advance: Bitcoin, November 2022. It is an example, not evidence.

- **H5** news-count surprise is higher on unusual market days than on other days.

## 5. EXP-07: run time

Stage timings reported by `run_intelligence` for one instrument per class, stored data, several repetitions, hardware stated.

## 6. Rules

- Test results are computed once with the frozen settings. If a bug forces a rerun, the bug, the fix and both results are recorded here.
- All detectors, all classes and all hypotheses are reported, including those that fail.
- Results on inserted anomalies and on documented events are never pooled.

## 7. EXP-08: adaptive limit and deviation metrics

Added on 2026-12-24, before any EXP-08 score was computed. Question: does the adaptive layer (`ml/adaptive`, shown beside the evaluated pipeline) find more than the fixed threshold 0.65, and what does it cost in false alarms?

**What was already known.** The EXP-04 test results on the same test segment, so this segment is no longer untouched. A trial on the EXP-04 *validation* segment (2026-12-23) suggested that the adaptive limit finds more single-day anomalies than 0.65 and raises more false alarms, that most of the gain comes from the trailing quantile and little from the regime, and that volume spikes stay mostly missed. The grid below was fixed with that knowledge.

**Data.** The EXP-04 snapshot, split and inserted anomalies: same 77 instruments, seeds and onset days, scale 1 only. The changed rows are recomputed with the EXP-04 functions, because the stored scores lack the raw return; onsets and component scores must equal the stored EXP-04 values, otherwise the run stops. The Isolation Forest and the autoencoder are fitted on the clean training segment only. No network access.

**Score and limits.** Score = deployed ensemble (weights 0.35 / 0.35 / 0.30, production code). For every day the limits, ranks and covariances use up to 250 earlier days; for the later days of a several-day anomaly these include its own earlier, changed days. Training days enter the history with in-sample Isolation Forest scores, as in the product. Dimensions with a degenerate scale are excluded as decided on the first day of the segment. A day without a score or limit is not an alarm.

| Row | Alarm when |
|---|---|
| `fixed_065` | score ≥ 0.65 (the product's flag) |
| `adaptive_limit` | score ≥ trailing conformal quantile, scaled by the volatility regime, with the frozen settings |
| `adaptive_no_regime` | the same with regime gain 0 |
| `adaptive_macro` | the same with the ECB stress index (CISS) moving the regime, weight 0.25 |
| `mahalanobis`, `cosine`, `vae` | that metric reaches its own adaptive limit (same α and gain; no floor) |
| `consensus_2of3` | at least two of the three metrics reach their limits |
| `adaptive_or_consensus` | `adaptive_limit` or `consensus_2of3` |
| `ensemble_default`, `lof`, `lstm_ae` | reference: stored EXP-04 scores at their 2 % limits from clean validation days |

**Settings, on validation data only.** α ∈ {0.01, 0.02, 0.03}, regime gain ∈ {0, 0.15, 0.30}, floor ∈ {0.20, 0.35}; the cap stays 0.90. One setting for all classes: the highest single-day recall (mean over types, then instruments, then the three classes) among the settings whose mean false-alarm rate is at most 2.0 % in every class. Ties go to the smaller gain, then the smaller α, then the higher floor. If no setting qualifies, the one with the lowest worst-class false-alarm rate is taken and this is reported. The result is frozen in `experiments/results/EXP-08_frozen_settings.json`; the test stage refuses to run without it and stores its hash. The settings then go into `ml/config.py`, whatever the test result is.

**Macro weight.** The planned grid {0, 0.25} needs the CISS series, which is not part of the frozen snapshot, and this experiment runs without network access. Therefore only weight 0 is available, and `adaptive_macro` is reported as *not evaluated*.

**If gain 0 is selected**, `adaptive_limit` and `adaptive_no_regime` are the same rule. An extra row `adaptive_with_regime` (gain 0.15) is then reported so that the regime question still has a test answer. It cannot change the frozen setting.

**Metrics** per asset class, instruments as the unit, intervals and tests as in EXP-04: single-day recall and recall by type; event recall on several-day anomalies, chance level and delay; false-alarm rate on clean days; false-alarm rate and single-day recall on turbulent days (volatility rank ≥ 0.75; instruments without such a day are left out); PR-AUC for rows with a graded score (score itself for `fixed_065` and the references, value ÷ limit of the day for the others) and recall at exactly 2 % false alarms on the test days for the same rows.

**Hypotheses.**
- **H6** `adaptive_limit` has a higher single-day recall than `fixed_065`. Its false-alarm rate is tested in the same way and reported with it; more recall alone is not an improvement.
- **H7** On test days the false-alarm rate of `adaptive_limit` is lower than that of `ensemble_default`, whose limit is not renewed (it drifted to 11 % on funds in EXP-04).
- **H8** Regime scaling lowers the false-alarm rate on turbulent days compared with the same limit without it.

**Known limits.** The anomalies are inserted by us. The test segment was used before. The new layer may lose; it is reported either way, and nothing is changed after the test stage.

## Deviations

| Date | Change | Reason |
|---|---|---|
| 2026-12-12 | Crypto venue is Coinbase Exchange, not Binance as in EXP-03 | `api.binance.com` was filtered on the test network (2 of 15 requests succeeded). Changed before any score was computed. |
| 2026-12-12 | EXP-06 timing: archive timestamps are converted from Tehran local time to UTC | The archive states no time zone. The first headlines on five events with a known minute (for example the SEC order of 2024-01-10, 20:44 UTC) fit only after this conversion. |
| 2026-12-12 | EXP-06 timing: only publishers with headlines in every quarter of 2020 to 2024 are used (16 of 77) | The archive adds publishers over the years (about 10,000 to 124,000 items a year), which would look like news surprise. |
| 2026-12-12 | EXP-06 timing: the agreement between headline sentiment and the sign of the return was not computed; only the number of headlines is tested | Scoring the headlines takes too long on this machine's CPU. Dropped before any result was seen. H5 is not affected. |
| 2026-12-12 | EXP-06 timing: "rolling as-of run" means blocks of 250 days, models fitted on earlier days only, 2 % threshold from the block before | Makes the protocol text concrete. |

The four EXP-06 entries were fixed before any headline was compared with a market day.
