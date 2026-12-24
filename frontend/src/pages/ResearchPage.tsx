import { ArrowUpRight } from 'lucide-react'
import { useScrollSpy } from '../hooks/useScrollSpy'
import { EXPERIMENTS_URL, docUrl } from '../data/project'

// Content summarises docs/05 (as implemented), docs/17 (evaluation) and docs/25 (limitations). Every number is copied from
// experiments/results via docs/17; nothing here is estimated.
const SECTIONS = [
  ['problem', 'Research problem'], ['objective', 'Objective'], ['methodology', 'Methodology'], ['fingerprinting', 'Behavioural fingerprinting'],
  ['anomaly', 'Anomaly detection'], ['escalation', 'Temporal escalation'], ['news', 'News intelligence'], ['correlation', 'Cross-source correlation'], ['risk', 'Risk & evidence'], ['adaptive', 'Adaptive layer'],
  ['evaluation', 'Evaluation'], ['limitations', 'Limitations'], ['future', 'Future work'],
] as const

// EXP-04 test segment: PR-AUC on single-day anomalies, then event recall on anomalies lasting several days (crypto, forex, funds).
const EXP04: Array<[string, string, string, string, string, string, string]> = [
  ['20-day z-score', '0.618', '0.928', '0.731', '0.426', '0.675', '0.519'],
  ['Isolation Forest', '0.476', '0.915', '0.615', '0.424', '0.798', '0.764'],
  ['LOF', '0.639', '0.802', '0.653', '0.574', '0.680', '0.682'],
  ['LSTM autoencoder', '0.598', '0.965', '0.784', '0.437', '0.788', '0.752'],
  ['Fingerprint only', '0.523', '0.870', '0.378', '0.510', '0.640', '0.435'],
  ['Ensemble, default weights (in the product)', '0.585', '0.956', '0.784', '0.464', '0.771', '0.711'],
  ['Ensemble, calibrated weights', '0.685', '0.965', '0.812', '0.590', '0.791', '0.743'],
  ['Calibrated ensemble + escalation', 'n/a', 'n/a', 'n/a', '0.725', '0.819', '0.741'],
]

export function ResearchPage() {
  const active = useScrollSpy(SECTIONS.map(([id]) => id))
  return <main id="main" className="page page-research">
    <header className="wrap research-opening">
      <p className="eyebrow">RESEARCH &amp; METHODOLOGY</p>
      <h1 className="display-title">A research-first approach to <em>market context.</em></h1>
      <p className="section-intro">What Aventra investigates, how the implemented pipeline works, what has been measured, and what has not. Methods describe the code as it runs today.</p>
    </header>
    <div className="wrap research-grid">
      <nav className="research-toc" aria-label="Research sections"><ol>{SECTIONS.map(([id, label], i) => <li key={id}><a href={`#${id}`} aria-current={active === id ? 'true' : undefined}><span>{String(i + 1).padStart(2, '0')}</span>{label}</a></li>)}</ol></nav>
      <article className="research-body">
        <section id="problem"><h2>Research problem</h2>
          <p>Market data, financial news and events are published by different sources, at different times and in different formats. When an instrument behaves unusually, an analyst must work out by hand whether it is unusual <em>for that instrument</em>, what else happened at the same time, and how much weight the combination deserves.</p></section>
        <section id="objective"><h2>Objective</h2>
          <p>Build an explainable pipeline that, for any instrument with permitted real data, detects behaviour that is unusual relative to the instrument’s own history, attaches temporally aligned news context, and produces a transparent risk signal with a verifiable evidence chain. The open research question is whether asset-specific behavioural fingerprints, combined with news context, improve on generic statistical rules.</p></section>
        <section id="methodology"><h2>Methodology</h2>
          <p>Data comes only from permitted providers, validated against the instrument’s capability profile and aligned to UTC and its own trading sessions. Features use past observations only (no centred windows), and a unit test checks that altering future rows leaves past features unchanged. Detectors are fitted on data before the scored window; experiments use chronological 70/15/15 splits with seed 42.</p></section>
        <section id="fingerprinting"><h2>Behavioural fingerprinting</h2>
          <p>For each dimension (return, volume, volatility, range, gap or drawdown, whichever the data supports), the baseline is the median and MAD × 1.4826 of the previous 120 observations; at least 60 are required, otherwise the status is <code>insufficient_history</code>. The robust z-score maps linearly from |z| = 2 (score 0) to |z| = 6 (score 1). A guarded update clips observations with |z| &gt; 4 before they enter the baseline, so one extreme session cannot redefine normal behaviour.</p></section>
        <section id="anomaly"><h2>Anomaly detection</h2>
          <p>The production score is an ensemble: 0.35 × a statistical z-score, 0.35 × the fingerprint score and 0.30 × an Isolation Forest (200 trees) fitted only on observations before the scoring window. ML scores are mapped to [0, 1] with the empirical distribution of training scores. Severity bands are ≥ 0.85 critical, ≥ 0.65 high (also the flag threshold) and ≥ 0.40 medium. LOF and an LSTM autoencoder are evaluated experimentally only; PELT change points are retrospective context and do not enter detection or risk.</p></section>
        <section id="escalation"><h2>Temporal escalation</h2>
          <p>The ensemble scores one session at a time, so several moderately unusual sessions in a row can all stay below its threshold. The escalation channel splits the fingerprint’s robust z-scores by direction (such as rising prices, falling prices or high volume), limits each to 2 units, standardises it on past sessions and accumulates it with an exponentially weighted moving average (factor 0.4). It reports the level against an alert limit learned from earlier sessions, the signal that drives it and the day the build-up started. These settings were chosen on validation data. Escalation has its own alert and does not enter the anomaly or risk score.</p></section>
        <section id="news"><h2>News intelligence</h2>
          <p>News for correlation and risk comes from Alpha Vantage <code>NEWS_SENTIMENT</code> (requires a key; covers US tickers, crypto and forex). Articles are cleaned, de-duplicated and linked to instruments by provider ticker tags or Instrument Master aliases; links below 0.6 confidence are dropped. Sentiment is measured by FinBERT on sentences of up to 64 tokens. Instruments without a permitted news source, including Indian equities, report news as unavailable rather than guessing. For them, headlines from the open GDELT project are shown separately where they can be matched; they enter neither correlation nor risk.</p></section>
        <section id="correlation"><h2>Cross-source correlation</h2>
          <p>For a flagged session, candidate news is news on the same instrument published between 24 h before the open and 12 h after the close. The correlation score is 0.30 × temporal proximity + 0.25 × asset match + 0.20 × |sentiment| + 0.25 × anomaly score. Semantic relevance (all-MiniLM-L6-v2) is reported as a tie-breaker. Results are stated as temporal alignment, never causation.</p>
          <p>A separate check compares directions: the news can support the price move, contradict it, be neutral, or be divided. It is not defined for exchange rates and yields, where a positive article has no clear price direction, and it does not change the risk score.</p></section>
        <section id="risk"><h2>Risk &amp; evidence</h2>
          <p>Risk = 100 × [0.25 × anomaly + 0.20 × fingerprint + anomaly × (0.15 × |sentiment| + 0.20 × correlation + 0.10 × temporal + 0.10 × detector agreement)]. Context terms are gated by the anomaly score, because without the gate ordinary sessions scored around 48 simply because news existed. Contributions decompose the score exactly. The evidence chain lists every contributing feature, the ensemble, the start of any build-up, each aligned article with its sentiment and correlation, and the final risk, each with provenance.</p></section>
        <section id="adaptive"><h2>Adaptive layer: additional signals</h2>
          <p>Each analysis also computes additional signals from earlier days only. They change neither the anomaly score, its fixed threshold nor the risk score. The adaptive limit is an alert limit that follows the asset’s own past scores and its volatility. Three further measures compare all signals of a day with the asset’s past together: Mahalanobis distance, cosine dissimilarity and the reconstruction error of a variational autoencoder. Exact Shapley values show how much each behaviour contributed to the anomaly score.</p>
          <p>The limit’s settings were chosen on validation data (EXP-08, below). An extra alert is not proof that the day was abnormal, and the other measures of this layer use uncalibrated defaults.</p></section>
        <section id="evaluation"><h2>Evaluation</h2>
          <p><strong>EXP-04</strong> inserts 21,680 anomalies of ten types into the test segments of 77 real series (20 cryptocurrencies, 27 exchange rates, 30 Indian mutual funds; 2021-12-12 to 2026-12-11). The protocol was written before any detector was scored. Alarm limits were set on validation days, at most 2% alarms. Results are means per asset class, never pooled:</p>
          <div className="table-scroll"><table className="data-table research-table"><caption className="sr-only">EXP-04 results per asset class</caption>
            <thead><tr><th scope="col">Detector</th><th scope="col">PR-AUC, one day: crypto</th><th scope="col">forex</th><th scope="col">funds</th><th scope="col">Recall, several days: crypto</th><th scope="col">forex</th><th scope="col">funds</th></tr></thead>
            <tbody>{EXP04.map(([detector, ...values]) => <tr key={detector}><th scope="row">{detector}</th>{values.map((v, i) => <td key={i}>{v}</td>)}</tr>)}</tbody></table></div>
          <p>Honest reading: weights chosen on validation data are significantly better than every other detector on crypto only. Escalation raises the recall of anomalies lasting several days on crypto (0.590 to 0.725), without a significant gain on forex and with none on funds, and it lowers single-day recall on crypto from 0.80 to 0.62 because both channels share the alarm budget. The same accumulation on ordinary z-scores does about as well, so the gain does not come from the fingerprint. The fingerprint’s strength is explanation: it names the changed signal in 83.7% of crypto cases, against 80.0% for ordinary z-scores and 63.1% for an occlusion analysis of the Isolation Forest. The product still runs the default weights; the calibrated ones are an experiment.</p>
          <p><strong>EXP-05</strong> runs the detectors on 41 documented public events. With a 2% alarm budget the ensemble raised an alarm on the event day or the next one in 34 cases, where 1.3 were expected by chance; a simple z-score reached 33. With the product’s fixed threshold of 0.65 it is 24 cases (0.3 expected). Most events were chosen by the authors, and an alarm comes after the close, not before the event. <a className="text-link" href="/replay">Step through each event</a></p>
          <p><strong>EXP-06</strong> tests the news branch. On 2,388 labelled financial tweets FinBERT reaches accuracy 0.727 and macro-F1 0.669. News volume was higher on unusual Bitcoin days (p = 0.008), but not significantly for Ether (p = 0.23). <strong>EXP-07</strong> measures run time: a repeated analysis took 0.6 to 0.8 s (median) on a laptop with stored data and without news, measured before the adaptive layer was added.</p>
          <p><strong>EXP-08</strong> compares the adaptive limit with the fixed limit of 0.65 on the EXP-04 test segments. The result is mixed. On crypto the adaptive limit finds fewer single-day anomalies (recall 0.476 against 0.571) at about the same false-alarm rate. On forex (0.915 against 0.881) and mutual funds (0.626 against 0.545) it finds more, with more false alarms (0.8% against 0.15%, and 1.1% against 0.5%). All three differences in recall are significant after correction.</p>
          <p>Earlier records: <strong>EXP-02</strong> checks the local FinBERT on Financial PhraseBank (2,264 sentences): accuracy 0.9717, macro-F1 0.9625. FinBERT was fine-tuned on this dataset, so these numbers are not a generalisation estimate. <strong>EXP-03</strong> was the 13-instrument pilot for EXP-04, and <strong>EXP-01</strong> is a superseded v0.1 record on Yahoo-era NSE data.</p>
          <p className="research-links"><a href={docUrl('17_MODEL_EVALUATION.md')} target="_blank" rel="noreferrer">Full evaluation <ArrowUpRight size={13} aria-hidden="true" /></a><a href={EXPERIMENTS_URL} target="_blank" rel="noreferrer">Experiment records <ArrowUpRight size={13} aria-hidden="true" /></a></p></section>
        <section id="limitations"><h2>Limitations</h2>
          <ul className="research-list">
            <li>Without provider keys, analysis covers crypto, forex and Indian mutual funds only; equities, ETFs, indices, rates and all news need keys.</li>
            <li>The product’s ensemble, correlation and risk weights and its thresholds are uncalibrated defaults; there is no trained risk model. Shapley values explain the anomaly score, not the risk score.</li>
            <li>The adaptive limit was worse than the fixed limit on crypto (EXP-08). It stays an additional signal.</li>
            <li>Indian equities have no permitted news source for correlation and risk; Alpha Vantage timestamps are assumed to be UTC.</li>
            <li>NSE sessions use the XBOM calendar as a proxy; historical sessions come from observed bars.</li>
            <li>FinBERT: English only, 64-token sentences, unweighted sentence mean, uncalibrated confidence.</li>
            <li>The inserted anomalies are our own design, and only instruments that still exist are included.</li>
            <li>Alarm limits set in calm months are too low for turbulent ones: on mutual funds a 2% budget became 9.3%.</li>
            <li>Not yet evaluated: equities, entity linking, the news direction check, risk calibration and the evidence chain with analysts.</li>
          </ul>
          <p className="research-links"><a href={docUrl('25_LIMITATIONS.md')} target="_blank" rel="noreferrer">All limitations <ArrowUpRight size={13} aria-hidden="true" /></a></p></section>
        <section id="future"><h2>Future work</h2>
          <ol className="research-list numbered">
            <li>Obtain keys for equities, ETFs and indices, then run EXP-04 on them.</li>
            <li>Decide whether the calibrated per-class weights should replace the defaults, and test another adaptive limit for crypto on new data.</li>
            <li>Refine instrument classification across the full master and measure its accuracy on a labelled sample.</li>
            <li>Find a permitted news source for Indian instruments; hand-label news to measure entity linking.</li>
            <li>Test the evidence chain with analysts and evaluate the news direction check.</li>
            <li>Train a risk model with SHAP explanations once labelled outcomes exist.</li>
          </ol></section>
      </article>
    </div>
  </main>
}
