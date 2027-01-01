// Response types mirroring the Flask API (backend/routes, ml/pipelines/intelligence.py). Keep in sync with docs/14_API_SPECIFICATION.md.

export type AssetClass = 'equity' | 'etf' | 'reit' | 'invit' | 'bond' | 'index' | 'mutual_fund' | 'forex' | 'crypto' | 'rate' | 'commodity'
export type ValueKind = 'price' | 'nav' | 'reference_rate' | 'yield' | 'index_level'

// Data-availability states surfaced by the API ("Data unavailable / insufficient source data").
export type DataState = 'INSTRUMENT_NOT_FOUND' | 'INVALID_INSTRUMENT_ID' | 'NO_PROVIDER_FOR_ASSET' | 'PROVIDER_UNAVAILABLE' | 'RATE_LIMITED'
  | 'INSUFFICIENT_HISTORY' | 'INSUFFICIENT_SOURCE_DATA' | 'ANALYSIS_FAILED'

export interface ProviderAttempt { provider: string; status: string; reason?: string | null; detail?: string | null }

export interface Capabilities { has_ohlc: boolean; has_volume: boolean; value_kind: ValueKind; minimum_history?: number; calendar?: string | null; timezone?: string | null; currency?: string | null }

export interface InstrumentSummary {
  instrument_id: string; symbol: string; name: string; asset_class: AssetClass; exchange: string | null; country: string | null
  currency: string | null; timezone: string | null; status: string; capabilities: Capabilities | null; class_source?: string | null; class_confidence?: number | null
  // Search results only (additive). Absent = the server did not say; the UI then shows nothing.
  recommended?: boolean; availability?: 'ready' | 'needs_key' | 'unknown'
}
export interface SearchResult { items: InstrumentSummary[]; next_cursor: string | null; query: string; master_size: number; master_status: string }

export interface DataSource {
  provider: string; provider_symbol?: string | null; is_demo: boolean; stale?: boolean; fetched_at?: string | null; notes?: string[]
  currency?: string | null; value_kind?: ValueKind; adjusted?: boolean; attribution?: string; attempts?: ProviderAttempt[]
  corporate_actions?: { status: string; items: CorporateAction[] }      // only from providers that publish them
}
/** A bonus, split, dividend or demerger. `adjusted`: earlier prices were corrected; `estimated`: no official factor exists, so the day is not scored. */
export interface CorporateAction { date: string; type: string; purpose: string; treatment: 'adjusted' | 'not_adjusted' | 'estimated' | 'none'; factor: number | null; description: string }

export interface Snapshot {
  instrument: Pick<InstrumentSummary, 'instrument_id' | 'symbol' | 'name' | 'asset_class' | 'exchange' | 'country' | 'currency' | 'timezone' | 'capabilities'>
  as_of: string; value_kind: ValueKind; last: number; previous: number | null; change_pct: number | null; change_bp: number | null; volume: number | null
  series: Array<{ timestamp: string; close: number }>; interval: string; data_source: DataSource; quality: { stale: boolean; age_days: number; rows_out: number }
}
export interface SnapshotItem { instrument_id: string; status: 'ok' | DataState; snapshot: Snapshot | null; error?: string; attempts?: ProviderAttempt[] }
export interface Watchlist { name: string; items: Array<{ instrument_id: string; symbol?: string; name?: string; asset_class?: AssetClass; status?: string }> }

export interface Job { id: number; type: string; instrument_id: string | null; status: 'queued' | 'running' | 'done' | 'failed'; attempts: number; error: string | null; updated_at: string | null }

export interface SentimentResult {
  label: 'positive' | 'neutral' | 'negative'; positive_probability: number; neutral_probability: number; negative_probability: number
  sentiment_score: number; confidence: number; model: string; model_version?: string | null
}
export interface EntityLink { instrument_id: string; entity_match_confidence: number; mapping_method: string }
export interface NewsItem { news_id: string; headline: string; source: string | null; url: string | null; published_at: string; is_demo: boolean; sentiment: SentimentResult | null; entity: EntityLink | null }

export interface ContributingFeature { feature: string; label: string; value: number; baseline_median: number; robust_z: number; direction: 'above' | 'below'; deviation_score: number; explanation: string }
export interface AnomalyResult {
  anomaly_id: string; trading_date: string; timestamp: string; anomaly_score: number; score_status?: 'scored' | 'not_scored'; severity: 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL'; is_anomaly: boolean
  scores: { statistical: number | null; fingerprint: number | null; isolation_forest: number | null }; model_agreement: number
  contributing_features: ContributingFeature[]; explanation?: string[]; score_semantics?: string
}

export interface CorrelationMatch {
  news_id: string; headline: string; source: string | null; url: string | null; published_at: string; sentiment: SentimentResult | null
  entity: { confidence: number; method: string }; category: { category: string; matched_keywords: string[]; method: string }
  relation: 'published_before_session' | 'published_during_session' | 'published_after_session_close'; hours_from_session: number
  components: { temporal_proximity: number; asset_match: number; sentiment_strength: number; anomaly_strength: number }
  correlation_score: number; semantic_relevance: number | null; sentiment_available: boolean
}
export interface Agreement { state: 'supports' | 'contradicts' | 'neutral_news' | 'mixed_news' | 'small_move' | 'market_only' | 'not_applicable' | 'unavailable'; label: string; sentiment: number | null; articles_scored: number; return: number | null; explanation: string; interpretation: string }
export interface Correlation {
  status: 'aligned_news_found' | 'no_aligned_news' | 'news_unavailable'; best_score: number; matches: CorrelationMatch[]
  window: { start: string | null; end: string | null; session_open: string; session_close: string }; interpretation?: string; agreement?: Agreement
}

export interface RiskComponent { name: string; description: string; value: number | null; weight: number; gate: number; contribution: number; available: boolean }
export interface RiskAssessment { score: number; level: 'LOW' | 'MODERATE' | 'ELEVATED' | 'HIGH'; basis: string; components: RiskComponent[]; method: string; disclaimer: string; max_reachable?: number; max_reachable_level?: string; max_reachable_reason?: string | null }

export interface EvidenceItem { timestamp: string; type: string; signal: string; description: string; value: number | null; source: string; url?: string | null; gap_minutes_from_previous: number | null; provenance?: Record<string, unknown> }
export interface Explanation { what: string; when: string; how_unusual: string; signals: string[]; news: string; timing: string; why: string; caveat: string; build_up?: string; agreement?: string }

export interface Assessment {
  event_id: string; trading_date: string; anomaly: AnomalyResult; correlation: Correlation; risk: RiskAssessment
  fingerprint_score: number | null; evidence: EvidenceItem[]; explanation: Explanation; escalation?: EscalationView | null; attribution?: Attribution; corporate_actions?: CorporateAction[]
}

export interface EscalationView { level: number | null; stage: 'quiet' | 'building' | 'alert' | 'insufficient_history'; driver: string | null; driver_label: string | null; signal_group: string | null; started: string | null; observations: number | null; explanation: string; started_at?: string }
export interface Escalation {
  status: string; reason?: string; current: EscalationView | null; alerts: Array<EscalationView & { date: string; until: string }>; series: Array<{ date: string; level: number | null }>
  method: { statistic: string; reference: number; clip: number; cap: number; alert_rate: number; in_risk_score: boolean; semantics: string }
}

export type DimensionUnit = 'shares' | 'fraction' | 'bp'
export interface FingerprintDimension { feature: string; label: string; unit: DimensionUnit; value: number | null; baseline_median: number | null; p05: number | null; p95: number | null; robust_z: number | null; deviation_score: number | null; weight: number }
export interface FingerprintPoint { date: string; value: number | null; median: number | null; lower: number | null; upper: number | null; robust_z: number | null }
export interface Fingerprint {
  as_of: string; score: number | null; level: string; status: string; version?: string; dimensions: FingerprintDimension[]; series: Record<string, FingerprintPoint[]>
  method: { baseline: string; window: number; min_history: number; guarded_update_z: number; score_mapping: string; weights: Record<string, number>; weights_status?: string }
}

export interface MarketPoint { date: string; open: number | null; high: number | null; low: number | null; close: number; volume: number | null; anomaly_score: number | null; is_anomaly: boolean; severity: string | null }

export interface IntelligenceAsset { instrument_id: string; symbol: string; name: string; asset_class: AssetClass; exchange: string | null; country: string | null; currency: string | null; timezone: string | null; calendar: string | null; is_demo: boolean }

export interface Intelligence {
  run_id: string; instrument_id: string; symbol: string; asset: IntelligenceAsset; capabilities: Capabilities; feature_set: string
  versions: Record<string, string | null>; generated_at: string; pipeline_version: string
  data_source: { market: DataSource; benchmark: { instrument_id?: string; name?: string; status: string; reason?: string } | null; news: { provider: string | null; is_demo: boolean; status: string; message: string | null; sentiment_status?: string } }
  market: { latest: { trading_date: string; open: number | null; high: number | null; low: number | null; close: number; volume: number | null; return_1: number | null; volatility_20: number | null; volume_ratio: number | null; change_bp: number | null }; series: MarketPoint[] }
  fingerprint: Fingerprint
  anomaly: { current: AnomalyResult; threshold: number; flagged_count: number; window: { start: string; end: string; bars: number }; change_points: { status: string; change_points: string[]; retrospective?: boolean } }
  escalation?: Escalation
  adaptive?: Adaptive      // absent in runs stored before the adaptive layer existed
  news: { status: 'ok' | 'no_relevant_news' | 'unavailable' | 'stale_cache'; message: string | null; items: NewsItem[]; sentiment_summary: { count: number; scored: number; labels: Record<'positive' | 'neutral' | 'negative', number>; mean_score: number | null } }
  current_assessment: Assessment
  events: Assessment[]
  lead_lag: { status: string; days_with_news: number; required?: number; lags: Array<{ lag_days: number; correlation: number; n: number }> }
  models: Record<string, unknown> & { isolation_forest?: { status?: string; reason?: string } | null }
  parameters: Record<string, unknown>
  disclaimer: string
}

// ───────── Adaptive layer: additional signals that are not validated. They never change the score, the 0.65 threshold or the risk score. ─────────

export type AttributionEffect = 'raises' | 'lowers'
export interface AttributionContribution { group: string; label: string; value: number; percent: number; effect: AttributionEffect }
export interface Attribution {
  status: 'ok' | 'nothing_to_attribute' | 'not_scored' | 'failed'; explains: 'ensemble_score' | 'mahalanobis_sq'
  score: number | null; base: number | null; sum_of_contributions: number | null; contributions: AttributionContribution[]; method: string | null; reason: string | null
}

export type VerdictState = 'calm_usual' | 'calm_unusual' | 'turbulent_usual' | 'turbulent_unusual' | 'flagged_fixed_only' | 'escalation_alert' | 'not_scored'
export type VerdictTone = 'positive' | 'warning' | 'elevated' | 'negative' | 'neutral'
export type RegimeLabel = 'calm' | 'normal' | 'turbulent' | 'unknown'
export type TriggerName = 'fixed_threshold' | 'adaptive_limit' | 'deviation_consensus' | 'escalation'
export interface NotAvailable { status: 'not_available'; reason: string | null }

export interface MacroContext {
  status: 'ok' | 'unavailable' | 'disabled' | 'not_available'; source?: string | null; name?: string | null; date?: string | null; value?: number | null; rank?: number | null
  used_in_limit?: boolean | null; attribution?: string | null; reason?: string | null
}
export interface DeviationMetric {
  name: 'mahalanobis' | 'cosine' | 'vae'; label: string; status: 'ok' | 'insufficient_history' | 'not_scored' | 'disabled' | 'failed'
  value: number | null; percentile: number | null; limit: number | null; beyond_limit: boolean; note: string
}
export interface MahalanobisContribution { feature: string; label: string; value: number; percent: number; effect: AttributionEffect }
export interface Deviations {
  status: string; reason?: string | null; beyond_count: number; consensus_min: number; excluded_dimensions: string[]; metrics: DeviationMetric[]
  mahalanobis_contributions: MahalanobisContribution[]; vae_model: { model_version: string; n_train: number; latent: number; seed: number; loaded_from_artifact: boolean } | null
}
export interface MapRegion { cx: number; cy: number; rx: number; ry: number; share: number }
export interface Trajectory { status: string; reason?: string | null; axes?: Array<{ label: string; explained: number }>; region?: MapRegion; plane_share?: number | null }
export interface AdaptiveDay {
  date: string; score: number | null; limit: number | null; regime: RegimeLabel; volatility_rank: number | null; ewma_return_z: number | null; x: number | null; y: number | null; outside: boolean | null
  mahalanobis_percentile: number | null; cosine_percentile: number | null; vae_percentile: number | null; triggers: TriggerName[]
}

export interface PumpCondition { name: string; label: string; met: boolean | null }
/** GDELT rows: `seen_at` is the time GDELT crawled the page, not the time of publication. */
export interface GdeltArticle { headline: string; url: string | null; source: string | null; seen_at: string; sentiment: SentimentResult | number | null }
export interface SentimentDynamics {
  status: 'ok' | 'no_relevant_news' | 'unavailable' | 'insufficient_history' | 'not_available'; reason?: string | null; source?: string | null; as_of?: string | null
  polarity?: number | null; velocity_per_day?: number | null; articles_72h?: number | null
  volume?: { status: 'ok' | 'insufficient_history'; bin_hours?: number | null; current?: number | null; baseline_mean?: number | null; baseline_bins?: number | null; spike?: boolean | null; limit?: number | null } | null
  /** `articles` is null for a day the source did not search: unknown, not zero. */
  series?: Array<{ at: string; polarity: number | null; articles: number | null }>; pump_pattern?: { met: number; of: number; conditions: PumpCondition[] } | null
  coverage?: { from: string; to: string } | null; attribution?: { text: string; url?: string | null } | string | null; articles?: GdeltArticle[]
}

export interface AlertTrigger { name: TriggerName; label: string; value: number | null; limit: number | null }
export interface MarketAlert {
  alert_id: string; instrument_id: string; symbol: string; name: string; trading_date: string; is_current: boolean; first_seen_at: string; triggers: AlertTrigger[]
  score: number | null; severity: string; risk: { score: number; level: string }; regime: RegimeLabel; state: VerdictState; attribution: Attribution
  path: Array<{ date: string; x: number | null; y: number | null; outside: boolean | null }>; region: MapRegion | null; narrative: string; event_id: string | null; validated: boolean
  withdrawn?: boolean      // a later analysis no longer raises this alert
}
export interface AlertList { alerts: MarketAlert[]; latest_event_id: string | null }

interface AdaptiveBase { reason: string | null; version: string; validated: boolean; notice: string }
export interface AdaptiveReady extends AdaptiveBase {
  status: 'ok'
  verdict: { state: VerdictState; headline: string; detail: string; tone: VerdictTone }
  current: { date: string; in_progress: boolean; score: number | null; score_status: 'scored' | 'not_scored'; fixed_limit: number; limit: number | null; base_quantile: number | null; ewma_return_z: number | null; triggers: TriggerName[] }
  regime: { label: RegimeLabel; volatility_rank: number | null; volatility: number | null; observations: number; limit_factor: number; macro: MacroContext }
  limit_method: {
    alpha: number; regime_gain: number; floor: number; cap: number; window: number; min_history: number; settings_source: string; window_days: number
    fixed_flags: number; adaptive_flags: number; only_fixed: number; only_adaptive: number; alarm_share: number | null; target_share: number
  }
  deviations: Deviations; trajectory: Trajectory; series: AdaptiveDay[]; sentiment: SentimentDynamics; alerts: MarketAlert[]
}
/** Unless `status` is ok, only the base fields are guaranteed. */
export type Adaptive = AdaptiveReady | (AdaptiveBase & { status: 'insufficient_history' | 'failed' })

// ───────── Order book (GET/POST /api/orderbook) ─────────

/** Null sides: not measured (sampled snapshots). */
export interface SidePair { bid: number | null; ask: number | null }
export interface OrderbookSecond {
  t: number; mid: number | null; spread_bps: number | null; imbalance: number | null; updates: number | null; quote_volatility_bps: number | null
  added: SidePair | null; removed: SidePair | null; traded: SidePair | null; updates_z: number | null
}
export interface OrderbookBaseline { status: string; have: number; need: number; z?: Record<string, number | null> | null }
export interface OrderbookSummary {
  spread_bps_median: number | null; imbalance_mean: number | null; quote_volatility_bps: number | null; updates_per_second: number | null; traded_notional: number | null; removed_notional: number | null
  cancelled_notional_estimate: number | null; cancel_to_fill_estimate: number | null; cancel_share_estimate: number | null; measured: string[]; estimated: string[]; baseline: OrderbookBaseline
}
export interface OrderbookIndicator {
  name: string; label: string; state: 'not_seen' | 'pattern_seen' | 'not_evaluated'; count: number; detail: string
  examples: Array<{ side: string; price: number; size: number; seconds_alive: number; distance_bps: number }>
}
export interface OrderbookCapture {
  capture_id: string; instrument_id: string; venue: string; symbol: string; status: 'running' | 'done' | 'partial' | 'failed'; reason: string | null; mode: 'stream' | 'sampled_snapshots'; simulation: boolean
  started_at: string; seconds: number; elapsed: number; messages: number; gap_check: 'ok' | 'gap' | 'not_available'; band_bps: number
  latest: { bid: number; ask: number; spread_bps: number | null; imbalance: number | null } | null; series: OrderbookSecond[]; summary: OrderbookSummary | null; indicators: OrderbookIndicator[]; caption: string; attribution: string
}
export interface OrderbookInfo {
  supported: boolean; reason: string | null; venue: string | null; symbol: string | null; mode: 'stream' | 'sampled_snapshots' | null; default_seconds?: number; max_seconds?: number
  active_capture_id: string | null; baseline: OrderbookBaseline | null; last_capture: OrderbookCapture | null
}

// GET /api/today and GET /api/today/peers/<id> (backend/services/today_service.py).
export interface TodayRow {
  instrument_id: string; symbol: string; name: string; short_name: string; asset_class: AssetClass; exchange: string | null; date: string | null; in_progress: boolean
  score: number | null; fixed_limit: number; adaptive_limit: number | null; ratio: number | null; unusual: boolean; state: VerdictState | null; triggers: TriggerName[]
  driver: { label: string; percent: number | null; source: 'attribution' | 'deviation' } | null; no_limit_reason: string | null; analysed_at: string
  freshness: { status: 'current' | 'older' | 'unknown'; missed_sessions: number | null; expected_date: string | null }
}
export interface TodayList { generated_at: string; analysed: number; ranked: TodayRow[]; without_limit: TodayRow[]; method: { ranking: string; unusual: string; validated: boolean } }
export interface PeerComparison {
  status: 'ok' | 'not_enough_assets' | 'no_data' | 'not_analysed'; sentence: string; instrument_id: string; day: string | null; asset_class: AssetClass | null
  compared: number; unusual: number; asset_unusual: boolean | null; wider_move_possible: boolean; definition: string
  limits: { min_assets: number; wide_min: number; wide_share: number; validated: boolean }
}

// GET /api/event-replays and /api/event-replays/<event id> (data/reference/event_replays.json, written by ml/evaluation/event_replay.py).
export type ReplayRule = 'fixed_threshold' | 'adaptive_limit' | 'escalation'
export interface ReplayDay { date: string; offset: number; score: number | null; adaptive_limit: number | null; escalation: number | null; signals: ReplayRule[] }
export interface ReplayEventBase { id: string; group: 'census' | 'act' | 'shock'; instrument_id: string; instrument_name: string; asset_class: AssetClass; date: string; title: string; source: string }
export interface ReplayReady extends ReplayEventBase {
  status: 'ok'; reason: null; observation: string; before: Record<ReplayRule | 'any', { days: number; first_offset: number | null }>; chance: Record<ReplayRule | 'any', number | null>; chance_rows: number
}
export type ReplayEvent = ReplayReady | (ReplayEventBase & { status: 'unavailable'; reason: string })
export type ReplayDetail = (ReplayReady & { days: ReplayDay[] }) | Exclude<ReplayEvent, ReplayReady>
export interface ReplayRuleSummary { events_with_signal_before: number; events_with_signal_on_the_day: number; expected_by_chance: number | null; p_at_least: number | null }
export interface ReplayList {
  generated_at: string; fixed_limit: number; escalation_limit: number; observations_before: number; observations_after: number; chance_method: string; limitations: string[]
  summary: { events: number; available: number; rules: Record<ReplayRule | 'any', ReplayRuleSummary> }; events: ReplayEvent[]
}

// 202 body of GET /api/intelligence/<id> while an analysis job is queued/running.
export interface AnalysisPending { status: 'queued' | 'running'; job: Job; previous_result: Intelligence | null; message: string }

// GET /api/health (backend/app.py).
export interface Health {
  status: 'ok' | 'degraded'; database: 'ok' | 'unavailable'; database_backend: string; instrument_master_size: number | null
  finbert_model_files: 'present' | 'missing'; synthetic_test_data: boolean; pipeline_version: string; job_mode: string
}

// Company families (backend/services/company_service.py). Source: GLEIF.
export interface CompanySummary {
  lei: string; legal_name: string; readable_name: { name: string; kind: 'transliterated' | 'other_language' } | null; country: string | null; jurisdiction: string | null; city: string | null
  status: string | null; category: string | null; lei_status: string | null; last_update: string | null; record_url: string; instrument_id: string | null; matched_by: 'isin' | 'name' | null
}
export interface CompanyRelation {
  child_lei: string; parent_lei: string; type: string | null; status: string | null; period_start: string | null; period_end: string | null; last_update: string | null
  corroboration: string | null; documents: string | null; record_status: string | null
}
export interface CompanyParent { status: 'known' | 'exception' | 'not_reported'; reason: string | null; company: CompanySummary | null; relation: CompanyRelation | null }
export interface CompanyChild extends CompanySummary { relation: CompanyRelation | null }
export interface CompanySource {
  provider: string; name: string; url: string; licence: string; licence_url: string; data_date: string | null; fetched_at: string; stale: boolean; stale_reason: string | null; limits: string[]
}
export interface NotInSource { status: 'unavailable'; reason: string }
export interface CompanyFamily {
  company: CompanySummary; parents: { direct: CompanyParent; ultimate: CompanyParent }; children: CompanyChild[]
  counts: { direct_children: number; direct_children_returned: number; ultimate_children: number | null; by_country: Record<string, number> }
  truncated: boolean; max_children: number; financials: NotInSource; ownership_percentages: NotInSource; source: CompanySource
}
export interface CompanySearch { query: string; searched_by: 'name' | 'isin' | 'lei'; items: Array<CompanySummary & { exact: boolean }>; total: number; source: CompanySource }
export interface CompanyOfInstrument { instrument_id: string; lei: string; matched_by: 'isin' | 'name'; company: CompanySummary; source: CompanySource }
