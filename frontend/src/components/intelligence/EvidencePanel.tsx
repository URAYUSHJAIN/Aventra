import type { Assessment } from '../../types/api'
import { fmtDate, fmtDateTime } from '../../utils/format'
import { readable } from '../../utils/verdict'
import { DayLabel } from '../adaptive/common'
import { Panel } from '../common/Panel'
import { EvidenceChain } from './EvidenceChain'

const gapText = (minutes: number) => (minutes < 120 ? `${Math.round(minutes)} min` : minutes < 2880 ? `${Math.round(minutes / 60)} h` : `${Math.round(minutes / 1440)} days`)

/** `flagged`: the day crossed a limit. Other days show the same record without claiming that anything was flagged. */
export function EvidencePanel({ assessment, timeZone, id, flagged = assessment.anomaly.is_anomaly }: { assessment: Assessment; timeZone?: string | null; id?: string; flagged?: boolean }) {
  const { explanation, evidence } = assessment
  const close = assessment.correlation.window.session_close
  // Older results say such a day "deviated from its baseline", which reads like an alert.
  const what = flagged || assessment.anomaly.contributing_features.length === 0 || /stayed below/.test(explanation.what) ? readable(explanation.what) : `Some signals were outside their usual range on ${fmtDate(assessment.trading_date)}, but not enough to raise an alert.`
  return <Panel id={id} className="panel-evidence" eyebrow="EVIDENCE CHAIN" titleId="evidence-title" title={<>{flagged ? 'Why this was flagged' : 'What the evidence shows'} · <DayLabel date={assessment.trading_date} /></>}>
    <p className="adaptive-lead">{what}</p>
    <EvidenceChain assessment={assessment} timeZone={timeZone} />
    <details className="disclosure"><summary>The same in sentences</summary><dl className="explanation">
      <div><dt>When</dt><dd>{readable(explanation.when)}</dd></div>
      <div><dt>How unusual</dt><dd>{explanation.how_unusual}</dd></div>
      {explanation.build_up && <div><dt>Build-up</dt><dd>{readable(explanation.build_up)}</dd></div>}
      <div><dt>Associated news</dt><dd>{explanation.news}</dd></div>
      {explanation.timing !== 'Not applicable.' && <div><dt>Timing</dt><dd>{explanation.timing}</dd></div>}
      {explanation.agreement && <div><dt>News tone vs price move</dt><dd>{explanation.agreement}</dd></div>}
      <div><dt>Why this risk level</dt><dd>{explanation.why}</dd></div>
    </dl></details>
    <details className="disclosure">
      <summary>Timestamped record ({evidence.length} items)</summary>
      <ol className="evidence-timeline">{evidence.map((item, index) => <li key={index} className={`evidence-${item.type}`}>
        <div className="evidence-time"><time dateTime={item.timestamp}>{fmtDateTime(item.timestamp, timeZone)}</time>{item.timestamp === close && <small>session close</small>}{item.gap_minutes_from_previous ? <small>+{gapText(item.gap_minutes_from_previous)}</small> : null}</div>
        <div className="evidence-body"><span className="evidence-type">{item.type}</span><p>{item.url ? <a href={item.url} target="_blank" rel="noreferrer">{item.description}</a> : readable(item.description)}</p><small>source: {item.source}</small></div>
      </li>)}</ol>
    </details>
    <p className="note caveat">{explanation.caveat}</p>
  </Panel>
}
