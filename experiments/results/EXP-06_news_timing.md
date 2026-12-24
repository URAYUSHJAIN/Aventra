# EXP-06 news branch: timing

Generated 2026-12-12T18:04:51Z by `py -3.12 -m ml.evaluation.news_branch timing`. Protocol: experiments/PROTOCOL.md §4.

Dataset: maryamfakhari/crypto-news-coindesk-2020-2025 (CC BY-NC 4.0; CoinDesk Data through the CryptoCompare API), 2020-01-01 to 2024-12-31. 16 of 77 publishers have headlines in every quarter and are used: 62051 headlines linked to the two assets.

Surprise: robust z-score of log(1 + headlines) against the previous 120 days. Reference: all time shifts of the news series by at least 30 days.

| Asset | Days | Unusual days | Headlines | Surprise, unusual days | Surprise, other days | Gap | Shifted mean | p | Surprise > 2, unusual days | Surprise > 2, other days |
|---|---|---|---|---|---|---|---|---|---|---|
| CRYPTO:CB-BTC-USD | 1767 | 41 | 34676 | 0.63 | -0.05 | 0.69 | 0.00 | 0.0076 | 12% | 4% |
| CRYPTO:CB-ETH-USD | 1767 | 54 | 27375 | 0.05 | -0.10 | 0.15 | 0.00 | 0.23 | 4% | 2% |

Illustration fixed in advance: Bitcoin, November 2022.

| Date | Return | Score | Unusual | Escalation | Headlines | Surprise |
|---|---|---|---|---|---|---|
| 2022-11-01 | -0.05% | 0.00 |  | 0.06 | 35 | +3.5 |
| 2022-11-02 | -1.60% | 0.00 |  | 0.23 | 52 | +4.4 |
| 2022-11-03 | +0.27% | 0.00 |  | 0.19 | 34 | +3.5 |
| 2022-11-04 | +4.64% | 0.05 |  | 0.61 | 29 | +3.1 |
| 2022-11-05 | +0.74% | 0.00 |  | 0.54 | 22 | +2.5 |
| 2022-11-06 | -1.84% | 0.36 | yes | 0.06 | 11 | +1.0 |
| 2022-11-07 | -1.51% | 0.00 |  | 0.17 | 33 | +2.7 |
| 2022-11-08 | -9.92% | 0.30 |  | 0.78 | 37 | +3.4 |
| 2022-11-09 | -14.33% | 0.68 | yes | 1.14 | 28 | +2.7 |
| 2022-11-10 | +10.46% | 0.40 | yes | 0.90 | 43 | +3.3 |
| 2022-11-11 | -3.08% | 0.00 |  | 0.88 | 21 | +1.6 |
| 2022-11-12 | -1.35% | 0.30 |  | 0.52 | 15 | +1.1 |
| 2022-11-13 | -2.87% | 0.00 |  | 0.71 | 11 | +0.5 |
| 2022-11-14 | +1.77% | 0.01 |  | 0.57 | 29 | +2.2 |
| 2022-11-15 | +1.73% | 0.13 |  | 0.60 | 31 | +2.3 |
| 2022-11-16 | -1.38% | 0.00 |  | 0.53 | 24 | +1.9 |
| 2022-11-17 | +0.21% | 0.00 |  | 0.28 | 40 | +2.8 |
| 2022-11-18 | +0.00% | 0.00 |  | 0.21 | 26 | +2.0 |
| 2022-11-19 | +0.01% | 0.00 |  | 0.20 | 18 | +1.4 |
| 2022-11-20 | -2.58% | 0.00 |  | 0.30 | 17 | +1.3 |
| 2022-11-21 | -3.03% | 0.00 |  | 0.68 | 38 | +2.7 |
| 2022-11-22 | +2.79% | 0.00 |  | 0.47 | 38 | +2.7 |
| 2022-11-23 | +2.39% | 0.00 |  | 0.58 | 42 | +2.7 |
| 2022-11-24 | +0.00% | 0.00 |  | 0.41 | 24 | +1.7 |
| 2022-11-25 | -0.46% | 0.00 |  | 0.24 | 29 | +2.0 |
| 2022-11-26 | -0.36% | 0.00 |  | 0.15 | 17 | +1.2 |
| 2022-11-27 | -0.19% | 0.00 |  | 0.14 | 20 | +1.4 |
| 2022-11-28 | -1.30% | 0.00 |  | 0.09 | 35 | +2.3 |
| 2022-11-29 | +1.43% | 0.00 |  | 0.28 | 35 | +2.3 |
| 2022-11-30 | +4.44% | 0.00 |  | 0.79 | 37 | +2.4 |

Timing does not show that news caused a move or the reverse. Two assets, one aggregated English-language feed.
