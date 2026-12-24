import type { ReactNode } from 'react'
import { AdaptiveLimitPanel } from '../components/adaptive/AdaptiveLimitPanel'
import { AttributionPanel } from '../components/adaptive/AttributionPanel'
import { BehaviourMap } from '../components/adaptive/BehaviourMap'
import { DayLabel } from '../components/adaptive/common'
import { OrderBookPanel } from '../components/adaptive/OrderBookPanel'
import { ErrorBoundary } from '../components/common/ErrorBoundary'
import { Fold } from '../components/intelligence/AnalysisSections'
import { AnomalyPanel } from '../components/intelligence/AnomalyPanel'
import { CorrelationPanel } from '../components/intelligence/CorrelationPanel'
import { EscalationPanel } from '../components/intelligence/EscalationPanel'
import { EvidencePanel } from '../components/intelligence/EvidencePanel'
import { FingerprintPanel } from '../components/intelligence/FingerprintPanel'
import { IntelligenceWorkspace, type WorkspaceContext, type WorkspaceSection } from '../components/intelligence/IntelligenceWorkspace'
import { NewsPanel } from '../components/intelligence/NewsPanel'
import { RiskPanel } from '../components/intelligence/RiskPanel'
import type { Assessment } from '../types/api'
import { fmtRiskScore } from '../utils/format'
import { alertLine, anomalyLine, behaviourLine, buildUpLine, correlationLine, evidenceLine, newsLine, riskLine } from '../utils/sections'

const assessed = (_data: unknown, focus: Assessment | null) => focus !== null

// Only sections the backend actually returns (no Financials tab: there is no fundamentals endpoint).
const SECTIONS: WorkspaceSection[] = [{ id: 'overview', label: 'Overview' }, { id: 'limit', label: 'Adaptive limit' }, { id: 'drivers', label: 'Drivers' }, { id: 'map', label: 'Behaviour map' },
  { id: 'alert', label: 'Alert report', when: (_data, _focus, alert) => alert !== null }, { id: 'behaviour', label: 'Behaviour' }, { id: 'anomaly', label: 'Price & anomaly' }, { id: 'escalation', label: 'Build-up' }, { id: 'news', label: 'News' },
  { id: 'correlation', label: 'Correlation', when: assessed }, { id: 'risk', label: 'Risk', when: assessed }, { id: 'evidence', label: 'Evidence', when: assessed },
  { id: 'orderbook', label: 'Order book', when: (data) => data.asset.asset_class === 'crypto' }]

/** One open panel; an error inside it leaves the rest of the page in place. */
function Safe({ resetKey, name, children }: { resetKey: string; name: string; children: ReactNode }) {
  return <ErrorBoundary resetKey={resetKey} message={`${name} could not be shown. The other panels are not affected.`}>{children}</ErrorBoundary>
}

/** Alert days below the fixed limit have no stored correlation, risk parts or evidence: one line says so, and links to any of the three still arrive here. */
function NotStored({ alert, setDay }: Pick<WorkspaceContext, 'alert' | 'setDay'>) {
  return <div className="fold-none" id="risk"><span id="correlation" /><span id="evidence" />
    <p>Correlation, risk details and evidence are not computed for this day. Aventra stores them for the latest day and for days at or above the fixed limit.{alert && ` The risk score was ${fmtRiskScore(alert.risk.score)} out of 100 (${alert.risk.level.toLowerCase()}).`}</p>
    <button type="button" className="chip-button" onClick={() => setDay(null)}>Show the latest day</button></div>
}

function Analysis({ data, date, latestDate, focus, alert, alertCard, setDay, rerun }: WorkspaceContext) {
  const key = `${data.run_id}|${date}`, timeZone = data.asset.timezone
  return <div className="ws-grid">
    <Safe resetKey={key} name="The adaptive limit"><AdaptiveLimitPanel id="limit" adaptive={data.adaptive} date={date} latestDate={latestDate} onRerun={rerun} /></Safe>
    <Safe resetKey={key} name="The explanation"><AttributionPanel id="drivers" attribution={focus?.attribution ?? alert?.attribution} date={date} onRerun={rerun} /></Safe>
    <Safe resetKey={key} name="The behaviour map"><BehaviourMap id="map" adaptive={data.adaptive} date={date} latestDate={latestDate} onRerun={rerun} /></Safe>
    <div className="full-analysis">
      <header><p className="eyebrow">FULL ANALYSIS</p><p>Every step behind the answer. Open a section for its charts, tables and sources.</p></header>
      {alert && <Fold id="alert" title="Alert report" resetKey={key} line={() => alertLine(alert)}>{alertCard}</Fold>}
      <Fold id="behaviour" title="Behaviour" resetKey={key} line={() => behaviourLine(data)}><FingerprintPanel fingerprint={data.fingerprint} /></Fold>
      <Fold id="anomaly" title="Price and anomaly" resetKey={key} line={() => anomalyLine(data, focus)}><AnomalyPanel data={data} focus={focus} date={date} alert={alert} onFocus={setDay} /></Fold>
      <Fold id="escalation" title="Build-up" resetKey={key} line={() => buildUpLine(data, focus)}><EscalationPanel data={data} focus={focus} date={date} /></Fold>
      <Fold id="news" title="News" resetKey={key} line={() => newsLine(data)}><NewsPanel news={data.news} timeZone={timeZone} sentiment={data.adaptive?.status === 'ok' ? data.adaptive.sentiment : undefined} /></Fold>
      {focus ? <>
        <Fold id="correlation" title="Correlation" resetKey={key} line={() => correlationLine(focus)}><CorrelationPanel assessment={focus} timeZone={timeZone} /></Fold>
        <Fold id="risk" title="Risk" resetKey={key} line={() => riskLine(focus)}><RiskPanel risk={focus.risk} notScored={focus.anomaly.score_status === 'not_scored'} title={<>Risk signal · <DayLabel date={date} /></>} /></Fold>
        <Fold id="evidence" title="Evidence" resetKey={key} line={() => evidenceLine(focus)}><EvidencePanel assessment={focus} timeZone={timeZone} flagged={focus.anomaly.is_anomaly || alert !== null} /></Fold>
      </> : <NotStored alert={alert} setDay={setDay} />}
      {data.asset.asset_class === 'crypto' && <Fold id="orderbook" title="Order book" resetKey={data.instrument_id} line={() => 'A live look at buy and sell orders, started by you. It is not part of the daily result.'}><OrderBookPanel key={data.instrument_id} instrumentId={data.instrument_id} /></Fold>}
    </div>
  </div>
}

export function IntelligencePage() {
  return <main id="main" className="page page-intelligence"><div className="wrap">
    <IntelligenceWorkspace sections={SECTIONS} intro={<header className="page-intro"><p className="eyebrow">AVENTRA INTELLIGENCE</p><h1 className="display-title">What changed, how unusual it is, and <em>what else was happening.</em></h1>
      <p className="section-intro">Choose an instrument. Aventra says whether its latest day is unusual for that asset, and shows what the answer is built on.</p></header>}>{(context) => <Analysis {...context} />}</IntelligenceWorkspace>
  </div></main>
}
