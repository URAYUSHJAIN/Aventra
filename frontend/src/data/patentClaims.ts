// The application's claims against what runs in Aventra. One row per claimed element; the wording of each element is our summary.
// Statuses are checked against the running app before a release: change them here only.
export type ClaimStatus = 'implemented' | 'partial' | 'not_implemented'
export interface ClaimElement { element: string; status: ClaimStatus; note: string; href?: string; linkLabel?: string; day?: 'adaptive_only' }      // `day`: open a day that only the adaptive limit caught, when one is stored
export interface Claim { id: string; title: string; elements: ClaimElement[] }

// Links that need an instrument open Bitcoin (keyless data) as an example.
const live = (section: string) => `/intelligence?id=CRYPTO:BTC-USDT#${section}`
const page = (path: string) => `${path}?id=CRYPTO:BTC-USDT`

export const PATENT = {
  title: 'Adaptive Behavioral Fingerprinting for Financial Market Anomaly Detection', number: '202611136513', type: 'Ordinary application, India', applicant: 'ABES Engineering College',
  filed: '14 November 2026', published: '18 December 2026', office: 'Awaiting request for examination', standing: 'Published, not granted', registry: 'https://ipindia.gov.in',
}

export const CLAIMS: Claim[] = [
  { id: 'Claim 1', title: 'The system: data in, fingerprint, deviation, alert', elements: [
    { element: 'Market data, news and sentiment ingestion', status: 'partial', note: 'Daily market data for the supported asset classes. News only where a permitted source exists. A live stream for Binance crypto, on demand.', href: live('news'), linkLabel: 'News panel' },
    { element: 'Low-latency sockets and continuous streams', status: 'partial', note: 'A real WebSocket stream, but in captures of 10 to 60 seconds, not a permanent feed.', href: live('orderbook'), linkLabel: 'Order book panel' },
    { element: 'Features extracted into unified vectors', status: 'partial', note: 'One vector per day from market data: returns and volatility, with volume and range where the data has them. News and order-book features are kept separate.', href: page('/behavioural-fingerprint'), linkLabel: 'Behavioural fingerprint' },
    { element: 'Fingerprint that adapts over rolling windows', status: 'implemented', note: 'Each asset is compared with its own recent past.', href: page('/behavioural-fingerprint'), linkLabel: 'Behavioural fingerprint' },
    { element: 'Statistical and neural deviation metrics', status: 'implemented', note: 'Computed once per day, not in real time.', href: live('map'), linkLabel: 'Behaviour map panel' },
    { element: 'Alerts with ranked reasons', status: 'implemented', note: 'Each alert lists what drove the score, in percent. Alerts raised only by distance explain the distance. Build-up alerts name the build-up; their percentages explain only that day’s score.', href: '/alerts', linkLabel: 'Alerts' },
  ] },
  { id: 'Claim 2', title: 'Order-book features', elements: [
    { element: 'Level 2 data: spread, depth imbalance, quote volatility', status: 'implemented', note: 'For Binance crypto pairs.', href: live('orderbook'), linkLabel: 'Order book panel' },
    { element: 'Cancellation-to-fill ratio', status: 'partial', note: 'An approximate estimate from changes in price levels minus trades.', href: live('orderbook'), linkLabel: 'Order book panel' },
    { element: 'Level 3 order-by-order data', status: 'not_implemented', note: 'Needs an authenticated or institutional feed.' },
  ] },
  { id: 'Claim 3', title: 'News and sentiment features', elements: [
    { element: 'Sentiment polarity, its speed of change, and news-volume spikes', status: 'partial', note: 'Only where a news source exists.', href: live('news'), linkLabel: 'News panel' },
    { element: 'Matching text with order-book updates at microsecond level', status: 'not_implemented', note: 'Order-book times are in microseconds; news times are not.' },
  ] },
  { id: 'Claim 4', title: 'Learning models', elements: [
    { element: 'Variational autoencoder', status: 'implemented', note: 'Trained for each instrument on earlier days only; needs 200 complete days.', href: live('map'), linkLabel: 'Behaviour map panel' },
    { element: 'Dynamic graph neural network', status: 'not_implemented', note: 'The claim names it as an alternative (“or”).' },
    { element: 'Continuous updating', status: 'partial', note: 'Refitted when a new trading day arrives. The newest 250 days are kept out of training.' },
  ] },
  { id: 'Claim 5', title: 'Tolerance that adapts to the market', elements: [
    { element: 'Tolerance adjusted to the volatility regime', status: 'implemented', note: 'Tested in EXP-08. The adaptive limit finds more inserted anomalies than the fixed limit on forex and mutual funds, with more false alarms, and fewer on crypto. The volatility scaling itself lowered recall on turbulent days.', day: 'adaptive_only', href: live('limit'), linkLabel: 'Adaptive limit panel' },
    { element: 'Macroeconomic volatility index', status: 'not_implemented', note: 'Shown as context only; it does not change the tolerance.', href: live('limit'), linkLabel: 'Adaptive limit panel' },
    { element: 'Intraday volume profiles', status: 'not_implemented', note: 'The analysis uses daily data.' },
  ] },
  { id: 'Claim 6', title: 'Deviation metrics and manipulation patterns', elements: [
    { element: 'Mahalanobis distance, cosine dissimilarity, reconstruction error', status: 'implemented', note: 'All three, each with its own limit.', href: live('map'), linkLabel: 'Behaviour map panel' },
    { element: 'Spoofing, quote stuffing and layered orders', status: 'partial', note: 'Unvalidated pattern indicators on Level 2 data. They are not proof of manipulation.', href: live('orderbook'), linkLabel: 'Order book panel' },
    { element: 'Pump-and-dump', status: 'partial', note: 'A checklist of conditions, not a detector.', href: live('news'), linkLabel: 'News panel' },
    { element: 'Identification in under a second', status: 'not_implemented', note: 'Indicators are computed once per second.' },
  ] },
  { id: 'Claim 7', title: 'Explanation and risk score', elements: [
    { element: 'SHAP or LIME explanation', status: 'implemented', note: 'Exact Shapley values, computed directly from the deployed score.', href: live('drivers'), linkLabel: 'Drivers panel' },
    { element: 'Composite normalised risk score', status: 'implemented', note: 'A weighted score from 0 to 100 with every part shown.', href: page('/risk-evidence'), linkLabel: 'Risk and evidence' },
    { element: 'Feature importance in percent, and trajectory maps', status: 'implemented', note: 'Percentages for each behaviour and a map of the last days.', href: live('map'), linkLabel: 'Behaviour map panel' },
  ] },
  { id: 'Claim 8', title: 'The method, end to end', elements: [
    { element: 'The complete method', status: 'partial', note: 'Works on daily data. It is not a high-throughput stream processor.', href: '/intelligence', linkLabel: 'Intelligence' },
    { element: 'A flag when a deviation exceeds an adaptively scaled threshold', status: 'implemented', note: 'Shown beside the fixed limit of 0.65.', day: 'adaptive_only', href: live('limit'), linkLabel: 'Adaptive limit panel' },
  ] },
  { id: 'Description [0036]–[0038]', title: 'Performance figures in the description', elements: [
    { element: '50,000 events per second, latency under 5 ms or 1 ms, GPU clusters, order-management integration', status: 'not_implemented', note: 'Aventra does none of these. They are not properties of this software.' },
  ] },
]
