# EXP-05_documented_events

Generated 2026-12-12T18:12:41Z by `py -3.12 -m ml.evaluation.known_events` (frozen EXP-04 settings sha256 `c0b6a39557f7a015`). Protocol: experiments/PROTOCOL.md §3.

Hits are alarms on the event observation or the next one at a 2 % alarm budget per instrument. `Chance` is the number of hits expected from each detector's own alarm rate before the event.

## census (10 events)

| Detector | Hits | Chance | p | Alarm in the 5 observations before | Chance | p | Alarm rate before |
|---|---|---|---|---|---|---|---|
| statistical | 9 / 10 | 0.3 | 1.8e-13 | 2 / 10 | 0.7 | 0.15 | 0.016 |
| isolation_forest | 6 / 10 | 0.3 | 1.7e-07 | 1 / 10 | 0.7 | 0.54 | 0.016 |
| lof | 3 / 10 | 0.3 | 0.0023 | 1 / 10 | 0.6 | 0.45 | 0.016 |
| lstm_ae | 8 / 10 | 0.3 | 3.2e-11 | 1 / 10 | 0.7 | 0.53 | 0.016 |
| fingerprint | 7 / 10 | 0.3 | 3.3e-09 | 2 / 10 | 0.7 | 0.15 | 0.016 |
| ensemble_default | 8 / 10 | 0.3 | 4e-11 | 1 / 10 | 0.8 | 0.55 | 0.016 |
| ensemble_calibrated | 8 / 10 | 0.3 | 3.2e-11 | 1 / 10 | 0.7 | 0.53 | 0.016 |
| cusum_rolling_z | 2 / 10 | 0.3 | 0.032 | 1 / 10 | 0.7 | 0.49 | 0.016 |
| escalation | 2 / 10 | 0.3 | 0.035 | 1 / 10 | 0.7 | 0.53 | 0.016 |
| two_channel_rolling_z | 7 / 10 | 0.3 | 9.4e-10 | 1 / 10 | 0.7 | 0.49 | 0.014 |
| two_channel | 7 / 10 | 0.3 | 2.6e-09 | 1 / 10 | 0.8 | 0.55 | 0.016 |
| production_default_0.65 | 3 / 10 | 0.0 | 5.6e-06 | 0 / 10 | 0.1 | 1 | 0.002 |

## act (23 events)

| Detector | Hits | Chance | p | Alarm in the 5 observations before | Chance | p | Alarm rate before |
|---|---|---|---|---|---|---|---|
| statistical | 18 / 23 | 0.7 | 3.8e-23 | 4 / 23 | 1.8 | 0.096 | 0.016 |
| isolation_forest | 18 / 23 | 0.7 | 1.6e-23 | 6 / 23 | 1.5 | 0.0031 | 0.016 |
| lof | 17 / 23 | 0.7 | 1.1e-21 | 4 / 23 | 1.5 | 0.061 | 0.016 |
| lstm_ae | 18 / 23 | 0.7 | 3.8e-23 | 4 / 23 | 1.7 | 0.08 | 0.016 |
| fingerprint | 14 / 23 | 0.6 | 6.7e-17 | 2 / 23 | 1.3 | 0.39 | 0.016 |
| ensemble_default | 18 / 23 | 0.7 | 2.5e-23 | 4 / 23 | 1.7 | 0.081 | 0.016 |
| ensemble_calibrated | 19 / 23 | 0.7 | 1.3e-25 | 6 / 23 | 1.6 | 0.0047 | 0.016 |
| cusum_rolling_z | 7 / 23 | 0.7 | 3.3e-06 | 4 / 23 | 1.6 | 0.067 | 0.016 |
| escalation | 6 / 23 | 0.7 | 4.4e-05 | 3 / 23 | 1.5 | 0.19 | 0.016 |
| two_channel_rolling_z | 18 / 23 | 0.7 | 6.4e-24 | 4 / 23 | 1.6 | 0.065 | 0.015 |
| two_channel | 18 / 23 | 0.6 | 1.3e-24 | 4 / 23 | 1.5 | 0.054 | 0.014 |
| production_default_0.65 | 15 / 23 | 0.2 | 0 | 0 / 23 | 0.3 | 1 | 0.004 |

## shock (8 events)

| Detector | Hits | Chance | p | Alarm in the 5 observations before | Chance | p | Alarm rate before |
|---|---|---|---|---|---|---|---|
| statistical | 6 / 8 | 0.2 | 2.3e-08 | 1 / 8 | 0.6 | 0.45 | 0.016 |
| isolation_forest | 8 / 8 | 0.2 | 3.5e-13 | 3 / 8 | 0.4 | 0.007 | 0.016 |
| lof | 6 / 8 | 0.2 | 2.1e-08 | 4 / 8 | 0.5 | 0.00086 | 0.016 |
| lstm_ae | 8 / 8 | 0.2 | 4.7e-13 | 3 / 8 | 0.5 | 0.01 | 0.016 |
| fingerprint | 7 / 8 | 0.2 | 1.2e-10 | 4 / 8 | 0.5 | 0.00076 | 0.016 |
| ensemble_default | 8 / 8 | 0.2 | 6.3e-13 | 3 / 8 | 0.5 | 0.012 | 0.016 |
| ensemble_calibrated | 7 / 8 | 0.2 | 1.8e-10 | 2 / 8 | 0.5 | 0.098 | 0.016 |
| cusum_rolling_z | 6 / 8 | 0.2 | 2.5e-08 | 1 / 8 | 0.6 | 0.46 | 0.016 |
| escalation | 5 / 8 | 0.2 | 1.6e-06 | 3 / 8 | 0.6 | 0.018 | 0.016 |
| two_channel_rolling_z | 7 / 8 | 0.2 | 1.3e-10 | 2 / 8 | 0.5 | 0.094 | 0.016 |
| two_channel | 8 / 8 | 0.2 | 3.7e-13 | 2 / 8 | 0.5 | 0.089 | 0.015 |
| production_default_0.65 | 6 / 8 | 0.1 | 3.8e-11 | 3 / 8 | 0.2 | 0.0011 | 0.007 |

## all (41 events)

| Detector | Hits | Chance | p | Alarm in the 5 observations before | Chance | p | Alarm rate before |
|---|---|---|---|---|---|---|---|
| statistical | 33 / 41 | 1.3 | 1.7e-42 | 7 / 41 | 3.0 | 0.029 | 0.016 |
| isolation_forest | 32 / 41 | 1.2 | 5.7e-41 | 10 / 41 | 2.7 | 0.00025 | 0.016 |
| lof | 26 / 41 | 1.2 | 7.4e-30 | 9 / 41 | 2.6 | 0.0009 | 0.016 |
| lstm_ae | 34 / 41 | 1.3 | 9.6e-45 | 8 / 41 | 2.9 | 0.0069 | 0.016 |
| fingerprint | 28 / 41 | 1.2 | 4.8e-34 | 8 / 41 | 2.5 | 0.0031 | 0.016 |
| ensemble_default | 34 / 41 | 1.3 | 9.9e-45 | 8 / 41 | 3.0 | 0.008 | 0.016 |
| ensemble_calibrated | 34 / 41 | 1.3 | 5.3e-45 | 9 / 41 | 2.9 | 0.002 | 0.016 |
| cusum_rolling_z | 15 / 41 | 1.2 | 4.1e-13 | 6 / 41 | 2.8 | 0.058 | 0.016 |
| escalation | 13 / 41 | 1.2 | 1.3e-10 | 7 / 41 | 2.9 | 0.022 | 0.016 |
| two_channel_rolling_z | 32 / 41 | 1.2 | 7.3e-42 | 7 / 41 | 2.7 | 0.017 | 0.015 |
| two_channel | 33 / 41 | 1.2 | 3.2e-44 | 7 / 41 | 2.7 | 0.018 | 0.015 |
| production_default_0.65 | 24 / 41 | 0.3 | 0 | 3 / 41 | 0.7 | 0.03 | 0.004 |

## Events

| Date | Instrument | Event | Return | Next | ensemble_default | ensemble_calibrated | escalation | two_channel |
|---|---|---|---|---|---|---|---|---|
| 2010-09-15 | FX:USDJPY | [Japanese Ministry of Finance yen intervention](https://www.mof.go.jp/english/policy/international_policy/reference/feio/foreign_exchange_intervention_operations.csv) | +2.63% | +0.12% | hit | hit | – | hit |
| 2011-03-18 | FX:USDJPY | [Japanese Ministry of Finance yen intervention](https://www.mof.go.jp/english/policy/international_policy/reference/feio/foreign_exchange_intervention_operations.csv) | +2.93% | -0.14% | hit | hit | hit | hit |
| 2011-08-04 | FX:USDJPY | [Japanese Ministry of Finance yen intervention](https://www.mof.go.jp/english/policy/international_policy/reference/feio/foreign_exchange_intervention_operations.csv) | +3.29% | -1.24% | hit | hit | – | hit |
| 2011-10-31 | FX:USDJPY | [Japanese Ministry of Finance yen intervention](https://www.mof.go.jp/english/policy/international_policy/reference/feio/foreign_exchange_intervention_operations.csv) | +2.96% | +0.26% | hit | hit | – | hit |
| 2022-09-22 | FX:USDJPY | [Japanese Ministry of Finance yen intervention](https://www.mof.go.jp/english/policy/international_policy/reference/feio/foreign_exchange_intervention_operations.csv) | -2.22% | +1.52% | – | – | – | – |
| 2022-10-21 | FX:USDJPY | [Japanese Ministry of Finance yen intervention](https://www.mof.go.jp/english/policy/international_policy/reference/feio/foreign_exchange_intervention_operations.csv) | +1.25% | -1.79% | hit | hit | – | hit |
| 2024-04-29 | FX:USDJPY | [Japanese Ministry of Finance yen intervention](https://www.mof.go.jp/english/policy/international_policy/reference/feio/foreign_exchange_intervention_operations.csv) | -0.35% | +0.46% | – | – | – | – |
| 2024-07-11 | FX:USDJPY | [Japanese Ministry of Finance yen intervention](https://www.mof.go.jp/english/policy/international_policy/reference/feio/foreign_exchange_intervention_operations.csv) | +0.07% | -1.76% | hit | hit | – | – |
| 2026-04-30 | FX:USDJPY | [Japanese Ministry of Finance yen intervention](https://www.mof.go.jp/english/policy/international_policy/reference/feio/foreign_exchange_intervention_operations.csv) | -2.02% | +0.36% | hit | hit | – | hit |
| 2026-07-30 | FX:USDJPY | [Japanese Ministry of Finance yen intervention](https://www.mof.go.jp/english/policy/international_policy/reference/feio/foreign_exchange_intervention_operations.csv) | -0.45% | -1.66% | hit | hit | hit | hit |
| 2015-01-15 | FX:USDCHF | [Swiss National Bank ends the minimum euro exchange rate](https://www.snb.ch/en/publications/communication/press-releases/2015/pre_20150115) | -13.92% | -0.46% | hit | hit | – | hit |
| 2015-08-11 | FX:USDCNY | [People's Bank of China changes the yuan central parity mechanism](https://fortune.com/2015/08/11/why-china-devalued-yuan/) | +1.86% | +0.96% | hit | hit | – | hit |
| 2015-12-09 | FX:USDZAR | [South Africa's president dismisses the finance minister (evening)](https://fortune.com/2015/12/10/south-africa-jacob-zuma-investors/) | -0.62% | +4.78% | hit | hit | – | hit |
| 2016-06-24 | FX:USDGBP | [United Kingdom votes to leave the European Union (result)](https://money.cnn.com/2016/06/24/investing/pound-crash-eu-referendum/) | +8.50% | +3.92% | hit | hit | – | hit |
| 2016-11-09 | FX:USDMXN | [United States presidential election result](https://money.cnn.com/2016/11/09/investing/mexican-peso-trump-us-election/) | +6.81% | +2.02% | hit | hit | – | hit |
| 2017-05-18 | FX:USDBRL | [Recording implicating Brazil's president becomes public](https://fortune.com/2017/05/18/brazil-markets-temer-scandal-reform) | +1.18% | +6.23% | hit | hit | – | hit |
| 2018-08-10 | FX:USDTRY | [United States doubles metal tariffs on Turkey](https://www.aljazeera.com/economy/2018/08/10/erdogan-says-turkey-economy-under-attack-as-trump-doubles-tariffs/) | +11.97% | +14.01% | hit | hit | hit | hit |
| 2021-03-20 | FX:USDTRY | [Turkey's central bank governor dismissed (Saturday)](https://www.aljazeera.com/economy/2021/3/22/turkish-lira-plunges-after-erdogan-sacks-central-bank-chief) | +8.65% | -0.13% | hit | hit | – | hit |
| 2021-12-20 | FX:USDTRY | [Turkey announces currency-protected deposits (evening)](https://www.aljazeera.com/economy/2021/12/21/turkish-lira-rebounds-after-erdogans-anti-dollarization-plan) | +5.38% | -26.73% | hit | hit | hit | hit |
| 2022-09-23 | FX:USDGBP | [United Kingdom mini-budget](https://en.wikipedia.org/wiki/September_2022_United_Kingdom_mini-budget) | +2.43% | +2.50% | hit | hit | – | hit |
| 2022-12-20 | FX:USDJPY | [Bank of Japan widens the yield-curve-control band](https://www.boj.or.jp/en/mopo/mpmdeci/state_2022/k221220a.htm) | -2.82% | -0.56% | – | – | – | – |
| 2024-12-03 | FX:USDKRW | [Martial law declared in South Korea (evening)](https://www.koreatimes.co.kr/economy/20250126/south-korean-won-suffers-second-steepest-depreciation-in-december-amid-martial-law-turmoil) | -0.09% | +1.03% | – | – | – | – |
| 2025-03-19 | FX:USDTRY | [Istanbul mayor detained](https://cyprus-mail.com/2025/03/19/turkeys-lira-plunges-to-record-low-after-erdogan-rivals-detention) | +3.65% | +0.02% | hit | hit | – | hit |
| 2021-09-07 | CRYPTO:CB-BTC-USD | [Bitcoin becomes legal tender in El Salvador](https://en.wikipedia.org/wiki/Bitcoin_in_El_Salvador) | -11.01% | -1.78% | hit | – | – | – |
| 2022-05-09 | CRYPTO:CB-BTC-USD | [TerraUSD loses its dollar peg](https://fortune.com/2022/05/09/bear-market-bitcoin-crash-29k-terra-stablecoin-ust-loses-peg/) | -11.61% | +3.07% | hit | hit | hit | hit |
| 2022-06-13 | CRYPTO:CB-BTC-USD | [Celsius Network pauses withdrawals](https://en.wikipedia.org/wiki/Celsius_Network) | -15.42% | -1.52% | hit | hit | hit | hit |
| 2022-11-08 | CRYPTO:CB-BTC-USD | [Binance announces a non-binding plan to take over FTX](https://www.coindesk.com/markets/2022/11/09/bitcoin-falls-below-17k-amid-latest-ftx-meltdown/) | -9.92% | -14.33% | hit | hit | hit | hit |
| 2023-03-10 | CRYPTO:CB-BTC-USD | [Silicon Valley Bank is closed by its regulator](https://en.wikipedia.org/wiki/Collapse_of_Silicon_Valley_Bank) | -0.67% | +1.93% | – | hit | – | – |
| 2016-11-09 | MF-IN:120716 | [Banknote demonetisation in India and the United States election result](https://en.wikipedia.org/wiki/2016_Indian_banknote_demonetisation) | -1.30% | +1.10% | – | – | hit | – |
| 2019-09-20 | MF-IN:120716 | [India cuts the corporate tax rate](https://www.business-standard.com/article/news-ani/sensex-closes-1-921-points-up-after-govt-cuts-corporate-tax-to-revive-growth-119092000791_1.html) | +5.31% | +2.89% | hit | hit | – | hit |
| 2021-02-01 | MF-IN:120716 | [Union Budget of India](https://www.thequint.com/news/business/sensex-nifty-markets-daily-update-figures-budget-day-parliament-2021) | +4.74% | +2.57% | – | hit | – | hit |
| 2022-02-24 | MF-IN:120716 | [Russia invades Ukraine](https://www.thequint.com/news/business/sensex-nifty-on-a-continuous-downward-slope-as-russia-declares-war-on-ukraine) | -4.78% | +2.52% | hit | hit | – | hit |
| 2024-06-04 | MF-IN:120716 | [Indian general election results](https://en.wikipedia.org/wiki/2024_Indian_general_election) | -5.85% | +3.34% | hit | hit | – | hit |
| 2013-08-28 | FX:USDINR | [Rupee record low in the 2013 emerging-market sell-off](https://www.business-standard.com/article/reuters/rupee-hits-life-low-of-68-85-loses-3-7-percent-in-a-day-113082800764_1.html) | +2.47% | -2.93% | hit | hit | hit | hit |
| 2020-03-12 | CRYPTO:CB-BTC-USD | [Pandemic sell-off in crypto markets](https://en.wikipedia.org/wiki/Cryptocurrency_bubble) | -38.81% | +16.07% | hit | hit | – | hit |
| 2020-03-12 | MF-IN:120716 | [Pandemic sell-off in Indian equities](https://www.business-standard.com/article/markets/market-live-markets-sensex-nifty-bse-nse-coronavirus-dow-jones-oil-120031200172_1.html) | -8.30% | +3.79% | hit | hit | hit | hit |
| 2020-03-23 | MF-IN:120716 | [Largest one-day fall of Indian equities](https://www.businesstoday.in/markets/stocks/story/sbe-nse-sensex-worst-day-in-history-crashes-252759-2020-03-23) | -12.89% | +2.53% | hit | – | hit | hit |
| 2021-05-19 | CRYPTO:CB-BTC-USD | [Crypto sell-off after Chinese regulatory notices](https://en.wikipedia.org/wiki/Cryptocurrency_bubble) | -14.29% | +10.60% | hit | hit | hit | hit |
| 2024-08-05 | CRYPTO:CB-BTC-USD | [Unwinding of yen carry trades](https://fortune.com/2024/08/05/bitcoin-price-plunges-ether-worst-drop/) | -7.06% | +3.74% | hit | hit | hit | hit |
| 2025-04-07 | MF-IN:120716 | [Tariff sell-off in Indian equities](https://www.business-standard.com/markets/news/sensex-posts-worst-fall-in-10-months-tanks-2-226-pts-on-trump-tariff-woes-125040700713_1.html) | -3.25% | +1.69% | hit | hit | – | hit |
| 2025-10-10 | CRYPTO:CB-BTC-USD | [Crypto liquidations after a tariff announcement](https://www.galaxy.com/insights/research/cryptos-flash-crash-liquidation-binance-adl-auto-deleveraging) | -7.18% | -1.96% | hit | hit | – | hit |

## Limitations

- Events other than the intervention census were chosen by the authors from public records; they are not a random sample.
- Market-shock days are documented because the market moved, so detecting them is easier by construction.
- Daily data: an alarm is available only after the day's close. Detection is not prediction.
- 41 events are few; events on the same instrument are treated as independent in the test.
