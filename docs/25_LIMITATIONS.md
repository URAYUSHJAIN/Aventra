# 25 — Limitations and Future Work

## Data and providers

- **Keys decide coverage.** Without keys, analysis is limited to Binance/Coinbase/CoinGecko crypto, Frankfurter/ECB forex and Indian mutual funds (NAV). The following are *listed and searchable* but return `PROVIDER_UNAVAILABLE`:
  - US and BSE equities/ETFs (Alpha Vantage key; the free tier allows 25 requests a day);
  - NSE equities, ETFs, REITs, InvITs, bonds and indices (Upstox token, personal use per Upstox). Equities, ETFs and indices also work without a key through NSE's MCP service, on a local computer only (`AVENTRA_NSE_MCP=1`);
  - rates and commodities (FRED key).
- **NSE's MCP service** (docs/06) is for local use; a public site needs NSE's written permission.
  - No fitted model is used on it, so the score rests on two detectors instead of three. This mix has not been evaluated on equities.
  - Prices and results disappear when the program stops. Alerts, "Unusual today" and event pages that read the database do not include them.
  - A demerger day is not scored, and removing its overnight gap also removes any real overnight move.
  - NSE answers "0 actions" for a symbol it does not recognise, so a missed bonus after a renamed symbol is possible.
- **News.** Alpha Vantage `NEWS_SENTIMENT` is the only news source for correlation and risk; it needs a key and covers US tickers, crypto and forex. GDELT headlines (no key) feed only the additional sentiment signals.
  - **Indian equities, mutual funds and rates have no news source for the risk score**, so their news status is `unavailable` and their risk basis is market-only.
  - Alpha Vantage timestamps carry no timezone and are **assumed to be UTC** (recorded in each item's provenance).
- **Calendars.** There is no XNSE calendar in exchange_calendars; **XBOM is the NSE proxy**. Phase 0 found known mismatches (Muhurat sessions and two unexplained dates), so historical sessions come from observed bars.
- **Classification.**
  - Classes come from listing fields and name rules. ETFs in the Upstox and SEC listings are detected by name, which is imperfect: only 88 ETFs were detected in the first Upstox classification.
  - OpenFIGI refinement (`--refine`) runs in batches and has not been run over the whole master.
  - `class_source` and `class_confidence` show how each class was decided.
- **Coverage gaps.**
  - CoinGecko history is limited to 365 days without a key, which is too short for some detectors.
  - Mutual-fund history comes from mfapi.in, which is community-run and has no published terms. AMFI is authoritative for the latest NAV.
  - US mutual funds, futures and MCX commodities are not supported.
  - US equities have no benchmark (no permitted index source); `relative_return` is unavailable for them.
- **Removed sources.**
  - Yahoo Finance: its terms prohibit automated collection.
  - Google News RSS: robots.txt disallows it.
  - Automated NSE downloads: NSE's terms prohibit them.

  Legacy v0.1 rows from these sources are excluded from production reads.
- **SEC fair access** asks for a real contact in the User-Agent. Set `AVENTRA_SEC_USER_AGENT`; the default names the project but has no contact address.

## Models

- **FinBERT.** English only, 64-token sentence inputs, unweighted sentence mean, uncalibrated confidence. Its PhraseBank evaluation overlaps with its training data.
- **Uncalibrated defaults.** The ensemble, severity, correlation and risk weights and thresholds in the product are defaults. EXP-04 tested ensemble weights chosen on validation data (they include LOF and differ per asset class), but the product does not use them. With the default weights the ensemble finds only 8 % of single-day volume spikes and 16 % of range spikes on crypto (calibrated: 53 % and 55 %).
- **Escalation** settings were chosen on validation data (EXP-04). The channel helps on crypto only, does not help on funds, and has its own alert state: an escalation alert without an ensemble flag does not create a stored event.
- **Alarm limits drift.** Limits set in calm months are too low for turbulent ones: in EXP-04 a 2 % budget became 9.3 % on mutual funds.
- **Adaptive alert limit** (EXP-08): finds fewer inserted anomalies than the fixed limit on crypto, and more on forex and mutual funds with more false alarms. At an equal 2 % false-alarm rate it finds fewer on those two as well. It is an additional signal and does not change the score, the 0.65 flag or the risk.
- **Order-book patterns** (spoofing-like, layering-like, quote stuffing) are rules checked with simulated data only. Normal market making also triggers them; they are not evidence of manipulation.
- **News/price direction check** is not defined for forex and rates (`not_applicable`) and has not been evaluated.
- **EXP-01** is a v0.1 record on Yahoo-era NSE data and cannot be reproduced with current providers without an Upstox token.
- **EXP-04 to EXP-06** use inserted anomalies of our own design, events mostly chosen by the authors, and instruments that still exist today.
- **Experimental parts.** The LSTM autoencoder and LOF are experimental (evaluation only). Change points are retrospective annotations.
- **Risk.** There is no trained risk model; risk is a transparent formula with exact linear contributions. Shapley values explain the anomaly score, not the risk score.
- **Correlation** is temporal and asset alignment, never causation. Lead/lag needs at least 20 news days.

## Engineering

- The API process keeps a small in-memory cache for sync mode only. The worker and API share state through the database.
- One gunicorn worker (FinBERT memory); the worker container scales horizontally on PostgreSQL (`SKIP LOCKED`).
- The frontend uses a manual router (every navigation is a full page load) and hand-drawn SVG charts.
- The patent application is published, not granted; `/patent` shows which parts of its claims the code implements. The research and review papers have no public link yet.
- One 3D view shows data (the behaviour tunnel on the analysis page); the other scenes are decorative. The three.js chunk (~133 kB gzip) loads when a scene comes near the screen. There is no "Financials" tab because no fundamentals endpoint exists.
- `pip install` of the backend requirements may upgrade shared packages in a global Python (it upgraded `packaging`, which conflicts with an unrelated Streamlit install on the development machine). Use a virtual environment.

## Future work (ordered)

1. Obtain the Alpha Vantage educational tier and/or an Upstox token, then run EXP-04 on equities, ETFs and indices.
2. Decide whether the calibrated per-class weights from EXP-04 (with LOF as a fourth component) should replace the defaults in the product, and test another adaptive limit for crypto on new data.
3. Run OpenFIGI refinement over the full equity/ETF master and measure classification accuracy on a labelled sample.
4. Find a permitted news source for Indian instruments; hand-label a news sample to measure entity linking.
5. Test the evidence chain with analysts, and evaluate the news/price direction check.
6. A trained risk model with SHAP once labelled outcomes exist.
