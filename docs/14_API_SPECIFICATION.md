# 14 — API Specification

Flask API served by `backend/app.py` (`create_app()`), prefix `/api`. All responses use one envelope:

```json
{ "success": true,  "data": { ... } }
{ "success": false, "error": "Human-readable message", "code": "PROVIDER_UNAVAILABLE", "attempts": [ ... ] }
```

- Timestamps are ISO-8601 **UTC**. Trading dates are `YYYY-MM-DD` in the instrument's exchange time; 24/7 markets use the UTC date.
- Stack traces and internal details are never returned.

## Instrument IDs

Every instrument path parameter is a **canonical ID** `NAMESPACE:CODE`, for example:
- `XNAS:AAPL`, `XNSE:RELIANCE`, `XBOM:500325`;
- `CRYPTO:BTC-USDT`, `CRYPTO:CB-BTC-USD`, `CRYPTO:CG-solana`;
- `FX:USDINR`, `MF-IN:122639`, `IDX:NSE-NIFTY`, `RATE:DGS10`.

Rules:
- IDs are validated with a strict pattern (letters, digits, `& - . ^ _`; no spaces, slashes or `..`). An invalid ID gives 400 `INVALID_INSTRUMENT_ID`.
- A bare v0.1 symbol (`RELIANCE`) is accepted and resolves to `XNSE:RELIANCE`.
- URL-encoding the colon (`%3A`) is optional.

## Status codes and data-availability states

Typed states mean "Data unavailable / insufficient source data"; `attempts[]` lists `{provider, status, reason, detail}` for each provider tried.

| HTTP | `code` | Meaning |
|---|---|---|
| 200 | — | Success |
| 202 | — | Analysis queued/running: `data = {status, job, previous_result, message}` |
| 400 | `INVALID_INSTRUMENT_ID`, `HTTP_ERROR` | Invalid input |
| 404 | `INSTRUMENT_NOT_FOUND` | Not in the Instrument Master (search first) / unknown anomaly or event ID |
| 413 | `HTTP_ERROR` | News text longer than 12,000 characters |
| 422 | `NO_PROVIDER_FOR_ASSET` | No permitted provider supports this instrument (listing only) |
| 422 | `INSUFFICIENT_HISTORY`, `INSUFFICIENT_SOURCE_DATA` | Too few valid observations / provider data failed validation |
| 503 | `PROVIDER_UNAVAILABLE`, `RATE_LIMITED` | Provider not configured (missing key), unreachable or rate-limited |
| 502 | `PROVIDER_UNAVAILABLE` | Unexpected provider error outside the router |
| 503 | — | Local model (FinBERT) unavailable (`/api/news/analyze`) |
| 500 | `INTERNAL_ERROR` | Unexpected error (details only in server logs) |

## Health, providers, instruments

| Method & path | Returns |
|---|---|
| `GET /api/health` | `status`, `database` (`ok`), `database_backend` (`postgresql`/`sqlite`), `instrument_master_size`, `job_mode`, `finbert_model_files`, `synthetic_test_data` (true only in tests), `pipeline_version` |
| `GET /api/providers` | Capability matrix: per provider `asset_classes, exchanges, fields, intervals, history, listing, search, credential_env, configured, rate_limit_per_minute, daily_budget, max_history_days, terms, health {circuit, last_hour}` |
| `GET /api/instruments/search?q=&asset_class=&exchange=&country=&limit=&cursor=` | `items[]` (InstrumentSummary), `next_cursor`, `query`, `master_size`, `master_status`. The query is ≤ 64 characters, limit 1–50, and `asset_class` is one of the 11 classes. Ranking: exact symbol → alias → name prefix → contains, then popularity; among otherwise equal results of a page, `ready` ones first. Each item also has `availability` and `recommended` (below). |
| `GET /api/instruments/<id>` | InstrumentSummary + `aliases`, `providers`, `data_providers[] {provider, provider_symbol, configured, reason}` |
| `POST /api/instruments/resolve` body `{"query": "..."}` | Creates master rows from providers that can search outside the listings (FRED series when `FRED_API_KEY` is set): `existing[]`, `created[]`, `providers[]` (unavailable reasons) |

Search items are InstrumentSummary + `match_rank` and:
- `availability`: `ready` (a provider covering the instrument works with the current configuration), `needs_key` (every covering provider misses a required key) or `unknown` (no covering provider is known without a network call). Computed from provider capabilities and configured keys only; it does not say that the provider will return data.
- `recommended`: `true` for at most one item, on the first page only. Rule: the top result must be an exact ID, symbol, name or alias match; among the exact matches of its asset class that are `ready`, the richest data wins (OHLC with volume before close only), then one with a stored analysis, then list order.

InstrumentSummary = `{instrument_id, symbol, name, asset_class, exchange, country, currency, timezone, status, isin, capabilities {has_ohlc, has_volume, value_kind, minimum_history}, class_source, class_confidence}`.

## Market data (provider → database → Flask; the browser never calls a provider)

| Method & path | Returns |
|---|---|
| `GET /api/market/<id>` | Snapshot: `instrument, as_of, value_kind, last, previous, change_pct` (null for yields), `change_bp` (yields only), `volume` (null when not provided), `series[] {timestamp, close}` (last 60 daily observations), `interval, data_source, quality {stale, age_days, rows_out}` |
| `GET /api/market/snapshots?ids=A,B` | `items[] {instrument_id, status: ok or a typed state, snapshot or null, error?, attempts?}` — up to 25 IDs, fetched concurrently; one failure never fails the batch |
| `GET /api/market/<id>/history?limit=250` | Validated daily observations `bars[] {timestamp, open, high, low, close, volume}` (null where the provider has no such field), `validation`, `data_source` |
| `GET /api/watchlists/default` | `{name, items[] {instrument_id, symbol, name, asset_class, exchange, currency} or {instrument_id, status: not_in_master}, configured_by: "AVENTRA_DEFAULT_WATCHLIST"}` — empty unless configured |

`data_source` = `{provider, provider_symbol, fetched_at, stale, currency, value_kind, adjusted, notes[], attribution?, corporate_actions?}`.
`corporate_actions` = `{status, items[] {date, type, purpose, treatment, factor, description}}`, only for providers that publish them. `treatment`: `adjusted`, `not_adjusted`, `estimated` (demerger: that day is not scored) or `none`. An assessment repeats the actions of its own day in `corporate_actions[]`.
`models.isolation_forest.status` is `not_permitted` when the source's terms forbid fitting a model; `scores.isolation_forest` is then null.

## Intelligence (asynchronous)

| Method & path | Returns |
|---|---|
| `GET /api/intelligence/<id>` | 200 full payload (a stored run younger than 15 min); **202** `{status, job, previous_result, message}` while an analysis is queued/running; a typed error if the last job failed within 10 min. `?refresh=1` queues a new run. `?view=summary` omits `fingerprint.series`, `adaptive.series` and `events[].evidence` (also in `previous_result`) and adds `view: "summary"`; any other `view` value is 400. |
| `POST /api/intelligence/<id>/runs` | 202 `{job}` — queue a fresh analysis (deduplicated per instrument) |
| `GET /api/jobs/<job_id>` | `{id, type, instrument_id, status: queued/running/done/failed, attempts, max_attempts, error, result, created_at, updated_at, run_after}` |
| `GET /api/fingerprint/<id>` | `score, level, status, as_of, version, dimensions[], series{dim: [...]}, method` |
| `GET /api/anomaly/<id>` | `current, threshold, flagged_count, window, change_points, flagged[], series[], models, escalation` (`escalation` is null for runs stored before the channel existed) |
| `POST /api/anomaly/detect` body `{"instrument_id": "..."}` (legacy `symbol` accepted) | Anomaly view after a forced run (sync mode) or 202 with a job |
| `GET /api/anomalies?instrument=&limit=` | Stored flagged anomalies (one instrument or all) |
| `GET /api/anomalies/<anomaly_id>` | One stored anomaly (`AN-<key>-<YYYYMMDD>`) |
| `GET /api/events?instrument=&limit=` | Stored correlated events |
| `GET /api/events/<event_id or instrument id>` | One event (`EV-<key>-<YYYYMMDD>`) or an instrument's events |
| `GET /api/risk/<id>` | `current` risk, `latest_flagged_event` risk, disclaimer |
| `GET /api/evidence/<anomaly_id or event_id>` | `evidence[]` (with `provenance`), `explanation`, `risk` |

### `GET /api/intelligence/<id>` payload

```text
run_id, instrument_id, symbol, generated_at, pipeline_version, disclaimer
asset          {instrument_id, symbol, name, asset_class, exchange, country, currency, timezone, calendar, is_demo}
capabilities   {has_ohlc, has_volume, value_kind, minimum_history, calendar, timezone, currency}
feature_set    ohlcv | ohlcv_continuous | close_volume | close | yield
versions       {feature_set, fingerprint, model, thresholds, pipeline}
feature_definitions, validation, timings_ms, models, parameters
data_source    {market, benchmark {instrument_id, name, status, reason?} | null, news {provider, status, message, sentiment_status}}
market         latest {trading_date, open, high, low, close, volume, return_1, volatility_20, volume_ratio, change_bp}; series[] over the scoring window
fingerprint    score, level, status, version, dimensions[] {feature, label, unit (fraction|shares|bp), value, baseline_median, p05, p95, robust_z, deviation_score, weight}, series, method
anomaly        current, threshold, flagged_count, window {start, end, bars}, change_points (retrospective)
escalation     status (ok | insufficient_history), reason?, current, alerts[] {date, until, …view}, series[] {date, level}, method (in_risk_score is false)
news           status (ok | no_relevant_news | unavailable | stale_cache), message, items[], sentiment_summary
current_assessment, events[]   Assessment (below)
lead_lag       status, days_with_news, lags[]
```

**Assessment** = `{event_id, trading_date, fingerprint_score, anomaly, correlation, risk, escalation, evidence[], explanation}`:

- `anomaly`:
  - `anomaly_id, trading_date, timestamp, anomaly_score (0–1), severity, is_anomaly`;
  - `scores {statistical, fingerprint, isolation_forest}, model_agreement`;
  - `contributing_features[]`.
- `correlation`:
  - `status (aligned_news_found | no_aligned_news | news_unavailable), window, best_score, interpretation`;
  - `matches[] {headline, source, url, published_at, sentiment, entity, category, relation, hours_from_session, components, correlation_score, semantic_relevance}`;
  - `agreement {state (supports | contradicts | neutral_news | mixed_news | small_move | market_only | not_applicable | unavailable), label, sentiment, articles_scored, return, explanation, interpretation}`.
- `escalation` (null without enough history): `level` (alert at 1.00), `stage (quiet | building | alert | insufficient_history), driver, driver_label, signal_group, started, started_at?, observations, explanation`.
- `risk`: `score (0–100), level, basis, components[] {name, value, weight, gate, contribution, available}, method, disclaimer`.
- `evidence[]`: `{timestamp, type, signal, description, value, source, url?, gap_minutes_from_previous, provenance}`.
- `explanation`: `what, when, how_unusual, signals[], build_up, news, agreement, timing, why, caveat`.

### Adaptive layer (additional signals, not validated)

- `anomaly.score_status`: `scored | not_scored` (then `anomaly_score` is 0.0 and means nothing). `risk.max_reachable, max_reachable_level, max_reachable_reason`: 55 without an aligned article, otherwise 100.
- `attribution` on `current_assessment` and every event: `status (ok | nothing_to_attribute | not_scored | failed), explains, score, base, sum_of_contributions, contributions[] {group, label, value, percent, effect}, method, reason`. Percentages total 100.0.
- `adaptive`: `status (ok | insufficient_history | failed), reason, version, validated, notice`; when `ok` also `verdict, current, regime, limit_method, deviations, trajectory, series[], sentiment, alerts[]`. Runs stored before 2026-12-23 have no `adaptive` key. `null` = unknown, also in `sentiment.series[].articles` for days the news source did not cover.
- `verdict.state`, also used as `alerts[].state`: `calm_usual, calm_unusual, turbulent_usual, turbulent_unusual, not_scored, flagged_fixed_only, escalation_alert`. An adaptive or consensus trigger has priority, then the fixed threshold (`flagged_fixed_only`), then a build-up that has reached its alert limit (`escalation_alert`); the last two have tone `elevated`. With fewer than 2 usable deviation metrics the detail says "Deviation metrics could not be evaluated today." and a positive tone becomes `neutral`.
- `alerts[].withdrawn`: `true` when a newer run judged that day and no rule was triggered any more. Runs whose adaptive layer failed withdraw nothing; a day that is triggered again becomes `false`.
- `sentiment`: `no_relevant_news` names only the period that was really searched; `articles_72h` is `null` when no article was found and less than 72 hours were covered. `unavailable` is used when the source failed and no stored article is recent enough. With `ok`, `reason` states a source failure or a shorter searched period.

| Method & path | Returns |
|---|---|
| `GET /api/alerts?instrument=<id>&limit=20` (1–100) | `alerts[]`: `is_current` alerts first, then newest `first_seen_at` first; and `latest_event_id` (newest in stream order, not necessarily `alerts[0]`) |
| `GET /api/alerts/<alert_id>` | One alert, 404 when unknown |
| `GET /api/alerts/stream` | Server-sent events `hello`, `alert`, `bye`; a comment every 15 s; ends after 120 s. Every event has an `id`, also `hello`, so a browser that has not received an alert yet can resume too. After a reconnect with `Last-Event-ID` everything since that position minus 60 s is sent: delivery is at least once, so clients de-duplicate by `alert_id`. Only alerts for an instrument's latest day are sent. At most 3 streams, then 503 `STREAM_BUSY` |

`first_seen_at` is the time an alert was first stored and never changes. Alerts appear when an analysis of daily data finishes; this is not a tick-by-tick feed. An alert of an unfinished day stays in the history if the finished day no longer triggers it, but it is no longer `is_current`.

## Unusual today and event replay

| Method & path | Returns |
|---|---|
| `GET /api/today` | The newest stored analysis of every analysed instrument, without series. Starts no analysis. `ranked[]` (highest `ratio` = score / adaptive limit first, rows with older data always after current ones), `without_limit[]` with `no_limit_reason`, `analysed`, `method`. Each row: `instrument_id, name, asset_class, date, score, fixed_limit, adaptive_limit, ratio, unusual, triggers[], driver, freshness {status (current, older, unknown), missed_sessions, expected_date}` |
| `GET /api/today/peers/<id>?day=YYYY-MM-DD` | How many analysed assets of the same class were unusual on that day (default: the asset's latest day): `status (ok, not_analysed, no_data, not_enough_assets), sentence, compared, unusual, asset_unusual, wider_move_possible, limits`. Two listings of one coin count once. 400 `INVALID_DAY` |
| `GET /api/event-replays` | `data/reference/event_replays.json` without the days: `summary` (signals before the event and on its day, per rule, with the number expected by chance), `chance_method`, `limitations[]`, `events[]`. 503 `REPLAYS_UNAVAILABLE` when the file is missing |
| `GET /api/event-replays/<event_id>` | One event with `days[]`: `date, offset, score, adaptive_limit, escalation, signals[]`. No prices. 404 when unknown |

"Unusual" means that the adaptive limit was reached or at least two deviation metrics were beyond their limits. The ranking and the peer limits (`PEER_*` in `ml/config.py`) are not validated.

## Order book (on demand, Binance crypto pairs)

| Method & path | Returns |
|---|---|
| `GET /api/orderbook/<id>` | `supported, reason, venue, symbol, mode (stream or sampled_snapshots), default_seconds, max_seconds, active_capture_id, baseline {status, have, need}, last_capture`. An unsupported instrument is a 200 with `supported: false` and a `reason`. |
| `POST /api/orderbook/<id>/captures` body `{"seconds": 30}` (10–60) | 202 Capture; joins a capture that is already running for the instrument. 400 for bad `seconds`, 422 `ORDERBOOK_UNSUPPORTED`, 429 `CAPTURE_BUSY` (two at once) or `CAPTURE_COOLDOWN` (30 s per instrument), both with a top-level `retry_after` in seconds |
| `GET /api/orderbook/captures/<capture_id>` | Capture: `status (running, done, partial, failed), reason, mode, elapsed, messages, gap_check, latest, series[]` (one item per second), `summary, indicators[], caption, attribution`. 404 when unknown |

- Captures are kept in memory (lost on restart, one API process only). Only the derived summary is stored, in `orderbook_captures`.
- Figures use quotes within 10 bp of the mid price. `summary.measured` and `summary.estimated` name the two kinds: cancellations are an **approximate estimate** (removed minus traded), too high or too low, because Level 2 data has no order IDs and trades cannot be matched to updates exactly.
- Seconds follow the exchange's own times. A second is closed only when newer data, or the answer to a ping, shows that nothing for it is missing, so `series` runs about half a second behind.
- Indicators are unvalidated patterns that ordinary market making also produces. They are not evidence of manipulation.
- `sampled_snapshots` is the fallback when the stream cannot be used. Updates, added, removed, per-second trades and cancellations are then `null`, and the indicators are `not_evaluated`. An indicator is also `not_evaluated` when too few price levels are quoted near the best price or no complete second was received.

## Company families (GLEIF)

| Method & path | Returns |
|---|---|
| `GET /api/companies/search?q=` | `query, searched_by (name, isin, lei), items[] (Company + exact), total, source`. `q` is 2–100 characters: a name, an ISIN or an LEI. Exact names first, at most 20 items; similar names stay in the list so that the user chooses. |
| `GET /api/companies/<lei>` | `company, parents {direct, ultimate}, children[] (Company + relation), counts {direct_children, direct_children_returned, ultimate_children, by_country}, truncated, max_children (300), financials, ownership_percentages, source`. 400 `INVALID_LEI` (20 characters, ISO 17442 check digits), 404 `COMPANY_NOT_FOUND`. |
| `GET /api/companies/by-instrument/<id>` | `instrument_id, lei, matched_by (isin, name), company, source`. By ISIN; when that gives no company, by the exact normalised legal name in the same country. Otherwise 404 `COMPANY_NOT_FOUND` (also for instruments that are not equities) or `INSTRUMENT_NOT_FOUND`. |

- Company = `lei, legal_name, readable_name {name, kind} (only when the legal name is in another script), country, jurisdiction, city, status, category, lei_status, last_update, record_url, instrument_id, matched_by`. `instrument_id` is set only for the same ISIN, or for the same normalised name of an equity in the same country; two different securities with that name give no link.
- Parent = `status (known, exception, not_reported), reason, company, relation`. Relation = `type, status, period_start, period_end, last_update, corroboration, documents, record_status`; missing values are `null`.
- `financials` and `ownership_percentages` are always `{status: "unavailable", reason: "not_in_source"}`: the source has neither. They are not zero.
- `source` has the data date, licence, fetch time, limits and `stale` / `stale_reason`. Answers are stored for 7 days (`company_cache`); an older copy is served, marked `stale`, only when GLEIF cannot be reached. Without a copy: 503 `PROVIDER_UNAVAILABLE` or `RATE_LIMITED`.

## News and sentiment

| Method & path | Returns |
|---|---|
| `POST /api/news/analyze` body `{"text": "..."}` | FinBERT result. **Original fields (unchanged):** `label, positive_probability, neutral_probability, negative_probability, sentiment_score`. **Added:** `sentiment, confidence` (uncalibrated), `model, model_version, timestamp, source: "user_input", text` |
| `GET /api/news?instrument=<id>&limit=20` (legacy `symbol=`) | `instrument_id, items[] {news_id, headline, source, url, published_at, is_demo, sentiment, entity {instrument_id, entity_match_confidence, mapping_method}}, data_source {provider, status, message, sentiment_status}` |
| `GET /api/news/<id>` | Same as above |

Frontend types: `frontend/src/types/api.ts` (keep in sync).
