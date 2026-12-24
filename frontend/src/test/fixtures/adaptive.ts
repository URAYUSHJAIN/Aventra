// Test values copied from the API contract (patent build specification, section 4). Shapes only: these are not measurements.
import type { AdaptiveDay, AdaptiveReady, Attribution, Intelligence, MarketAlert, OrderbookCapture, OrderbookInfo } from '../../types/api'
import demo from './intelligence-demo.json'

export const attribution: Attribution = {
  status: 'ok', explains: 'ensemble_score', score: 0.7015, base: 0, sum_of_contributions: 0.7015,
  contributions: [
    { group: 'return', label: 'Price return', value: 0.2418, percent: 34.5, effect: 'raises' }, { group: 'range', label: 'Intraday range', value: 0.2261, percent: 32.2, effect: 'raises' },
    { group: 'relative', label: 'Return vs benchmark', value: 0.0952, percent: 13.6, effect: 'raises' }, { group: 'volume', label: 'Trading volume', value: 0.0807, percent: 11.5, effect: 'raises' },
    { group: 'trend', label: 'Trend and momentum', value: 0.056, percent: 8.0, effect: 'raises' }, { group: 'volatility', label: '20-period volatility', value: 0.0017, percent: 0.2, effect: 'raises' },
  ],
  method: 'exact Shapley values over 6 behaviour groups; background = training median', reason: null,
}
const region = { cx: 0, cy: 0, rx: 5.12, ry: 4.62, share: 0.95 }

const day = (date: string, over: Partial<AdaptiveDay> = {}): AdaptiveDay => ({
  date, score: 0.1, limit: 0.41, regime: 'normal', volatility_rank: 0.6, ewma_return_z: 0.2, x: 0.5, y: -0.3, outside: false, mahalanobis_percentile: 0.5, cosine_percentile: 0.6, vae_percentile: 0.4, triggers: [], ...over,
})

export const alert: MarketAlert = {
  alert_id: 'AL-CRYPTO_CB-ETH-USD-20261204', instrument_id: 'CRYPTO:CB-ETH-USD', symbol: 'ETH-USD', name: 'Ethereum / USD', trading_date: '2026-12-04', is_current: false, first_seen_at: '2026-12-23T18:20:11Z',
  triggers: [{ name: 'adaptive_limit', label: 'Above the adaptive limit', value: 0.6502, limit: 0.35 }], score: 0.6502, severity: 'HIGH', risk: { score: 37.2, level: 'MODERATE' }, regime: 'normal', state: 'calm_unusual', attribution,
  path: [{ date: '2026-12-03', x: 3.01, y: -1.26, outside: false }, { date: '2026-12-04', x: 6.72, y: -3.15, outside: true }], region,
  narrative: 'On 4 Dec 2026 ETH-USD scored 0.65, above its adaptive limit of 0.35. Intraday range (42 %) and price return (40 %) explain most of the score. The period before it was normal.',
  event_id: null, validated: false,
}

export const adaptive: AdaptiveReady = {
  status: 'ok', reason: null, version: 'adaptive-v1', validated: false, notice: 'Additional signals. They do not change the anomaly score, the 0.65 threshold or the risk score.',
  verdict: { state: 'turbulent_usual', headline: 'The market is turbulent, but Ethereum is within its adjusted range.', detail: '20-day volatility is higher than on 100 % of the previous 250 days. The score 0.00 is below today’s limit of 0.41. The day is still in progress.', tone: 'warning' },
  current: { date: '2026-12-23', in_progress: true, score: 0, score_status: 'scored', fixed_limit: 0.65, limit: 0.41, base_quantile: 0.3565, ewma_return_z: -0.56, triggers: [] },
  regime: { label: 'turbulent', volatility_rank: 1, volatility: 0.0312, observations: 250, limit_factor: 1.15,
    macro: { status: 'ok', source: 'ecb_ciss', name: 'ECB Composite Indicator of Systemic Stress (US)', date: '2026-12-15', value: 0.0224, rank: 0.31, used_in_limit: false, attribution: 'Source: ECB', reason: null } },
  limit_method: { alpha: 0.02, regime_gain: 0.15, floor: 0.35, cap: 0.9, window: 250, min_history: 120, settings_source: 'provisional', window_days: 250, fixed_flags: 3, adaptive_flags: 3, only_fixed: 0, only_adaptive: 0, alarm_share: 0.012, target_share: 0.02 },
  deviations: {
    status: 'ok', beyond_count: 0, consensus_min: 2, excluded_dimensions: [],
    metrics: [
      { name: 'mahalanobis', label: 'Mahalanobis distance', status: 'ok', value: 1.863, percentile: 0.504, limit: 7.21, beyond_limit: false, note: 'Distance from the asset’s normal centre, allowing for how its signals move together.' },
      { name: 'cosine', label: 'Cosine dissimilarity', status: 'ok', value: 0.256, percentile: 0.892, limit: 0.41, beyond_limit: false, note: 'Compares the mix of deviations, not their size. Noisy on quiet days.' },
      { name: 'vae', label: 'Autoencoder reconstruction error', status: 'ok', value: 0.0345, percentile: 0.594, limit: 0.36, beyond_limit: false, note: 'How badly a variational autoencoder trained on earlier days reproduces this day.' },
    ],
    mahalanobis_contributions: [{ feature: 'volatility_20', label: '20-period volatility', value: 1.92, percent: 55.3, effect: 'raises' }], vae_model: { model_version: '0.1.0+2026-04-17', n_train: 1455, latent: 2, seed: 42, loaded_from_artifact: true },
  },
  trajectory: { status: 'ok', reason: null, axes: [{ label: 'Range + 20-period volatility', explained: 0.375 }, { label: 'Return + return vs benchmark', explained: 0.306 }], region, plane_share: 0.71 },
  series: [
    day('2026-12-03', { x: 3.01, y: -1.26 }),
    day('2026-12-04', { score: 0.6502, limit: 0.35, volatility_rank: 0.712, ewma_return_z: -4.81, x: 6.72, y: -3.15, outside: true, mahalanobis_percentile: 0.996, cosine_percentile: 0.344, vae_percentile: 0.997, triggers: ['fixed_threshold', 'adaptive_limit', 'deviation_consensus'] }),
    day('2026-12-05', { score: null, x: null, y: null, outside: null, mahalanobis_percentile: null, cosine_percentile: null, vae_percentile: null }),
    day('2026-12-23', { score: 0, regime: 'turbulent', volatility_rank: 1, mahalanobis_percentile: 0.504, cosine_percentile: 0.892, vae_percentile: 0.594 }),
  ],
  sentiment: {
    status: 'ok', reason: null, source: 'alpha_vantage_news', as_of: '2026-12-23T18:00:00Z', polarity: 0.21, velocity_per_day: 0.34, articles_72h: 41,
    volume: { status: 'ok', bin_hours: 24, current: 19, baseline_mean: 6.2, baseline_bins: 9, spike: true, limit: 13.7 },
    series: [{ at: '2026-12-22T18:00:00Z', polarity: -0.13, articles: 7 }, { at: '2026-12-23T18:00:00Z', polarity: 0.21, articles: 19 }],
    pump_pattern: { met: 1, of: 4, conditions: [
      { name: 'price_up', label: 'Price rise of 2 or more robust z', met: false }, { name: 'volume_up', label: 'Volume of 2 or more robust z', met: null },
      { name: 'news_spike', label: 'News volume spike', met: true }, { name: 'sentiment_rise', label: 'Sentiment rising by 0.2 or more per day', met: false }] },
  },
  alerts: [],
}

/** The demo payload with the adaptive layer dated to its own window: latest day, one flagged event, one alert day without an event. */
export const ALERT_ONLY_DAY = '2026-06-10'
export function demoWithAdaptive(change: (block: AdaptiveReady) => AdaptiveReady = (b) => b): Intelligence {
  const base = structuredClone(demo) as unknown as Intelligence
  const latest = base.current_assessment.trading_date, event = base.events[0]
  const own = (date: string, over: Partial<MarketAlert>): MarketAlert => ({ ...alert, alert_id: `AL-TEST_DEMO-${date.replace(/-/g, '')}`, instrument_id: base.instrument_id, symbol: base.symbol, name: base.asset.name, trading_date: date, ...over })
  base.current_assessment.attribution = { ...attribution, status: 'nothing_to_attribute', contributions: [], reason: 'The score is at its base value; there is nothing to attribute.' }
  event.attribution = attribution
  base.adaptive = change({
    ...adaptive, current: { ...adaptive.current, date: latest },
    series: [day('2026-06-09'), day(ALERT_ONLY_DAY, { score: 0.45, triggers: ['adaptive_limit'] }), day(event.trading_date, { score: event.anomaly.anomaly_score, x: 6.7, y: -3.1, outside: true, triggers: ['fixed_threshold', 'adaptive_limit'] }), day(latest, { score: 0, regime: 'turbulent', volatility_rank: 1 })],
    alerts: [own(event.trading_date, { event_id: event.event_id }), own(ALERT_ONLY_DAY, { score: 0.45 })],
  })
  return base
}

export const orderbookInfo: OrderbookInfo = { supported: true, reason: null, venue: 'binance', symbol: 'ETHUSDT', mode: 'stream', default_seconds: 30, max_seconds: 60, active_capture_id: null, baseline: { status: 'collecting_baseline', have: 2, need: 8 }, last_capture: null }

export const capture: OrderbookCapture = {
  capture_id: 'OB-3f9c1a', instrument_id: 'CRYPTO:ETH-USDT', venue: 'binance', symbol: 'ETHUSDT', status: 'running', reason: null, mode: 'stream', simulation: false,
  started_at: '2026-12-23T18:09:55.815334Z', seconds: 30, elapsed: 12, messages: 640, gap_check: 'ok', band_bps: 10, latest: { bid: 1514.03, ask: 1514.04, spread_bps: 0.066, imbalance: -0.243 },
  series: [{ t: 1, mid: 1514.035, spread_bps: 0.0661, imbalance: -0.243, updates: 579, quote_volatility_bps: 0.11, added: { bid: 1315200, ask: 1774760 }, removed: { bid: 1127030, ask: 1248972 }, traded: { bid: 1381, ask: 100 }, updates_z: null }],
  summary: null,
  indicators: [
    { name: 'spoofing_like', label: 'Large quote withdrawn unfilled', state: 'not_seen', count: 0, detail: 'No matching pattern in this capture.', examples: [] },
    { name: 'layering_like', label: 'Several quotes withdrawn together', state: 'not_seen', count: 0, detail: 'No matching pattern in this capture.', examples: [] },
    { name: 'quote_stuffing_like', label: 'Burst of quote updates without trades', state: 'not_evaluated', count: 0, detail: 'Needs 15 seconds of capture.', examples: [] },
  ],
  caption: 'Patterns like these also come from ordinary market making. This is not evidence of manipulation.', attribution: 'Market data: Binance public market data (non-commercial use)',
}
export const finishedCapture: OrderbookCapture = {
  ...capture, status: 'done', elapsed: 30,
  summary: { spread_bps_median: 0.066, imbalance_mean: -0.21, quote_volatility_bps: 0.12, updates_per_second: 304, traded_notional: 234472, removed_notional: 17014357, cancelled_notional_estimate: 16779884, cancel_to_fill_estimate: 71.6, cancel_share_estimate: 0.986,
    measured: ['spread', 'imbalance', 'quote_volatility', 'updates', 'traded', 'added', 'removed'], estimated: ['cancelled', 'cancel_to_fill', 'cancel_share'], baseline: { status: 'collecting_baseline', have: 3, need: 8, z: null } },
}
