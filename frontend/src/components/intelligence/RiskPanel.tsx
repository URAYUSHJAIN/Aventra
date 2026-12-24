import type { ReactNode } from 'react'
import type { RiskAssessment } from '../../types/api'
import { fmtRiskScore } from '../../utils/format'
import { Badge, riskTone } from '../common/Badge'
import { Panel } from '../common/Panel'

const BASIS_TEXT: Record<string, string> = {
  market_and_news: 'Market behaviour and aligned news',
  market_only_no_aligned_news: 'Market behaviour only: no aligned news found',
  market_only_news_unavailable: 'Market behaviour only: news context unavailable',
}

export function RiskPanel({ risk, title = 'Risk signal', id, notScored = false }: { risk: RiskAssessment; title?: ReactNode; id?: string; notScored?: boolean }) {
  const max = Math.max(...risk.components.map((c) => c.weight * 100), 1)
  const parts = risk.components.map((c, index) => ({ ...c, index })).filter((c) => c.contribution > 0)
  return <Panel id={id} className="panel-risk" eyebrow="EXPLAINABLE RISK" titleId="risk-title" title={title} aside={notScored ? <Badge>Not scored</Badge> : <Badge tone={riskTone(risk.level)}>{risk.level}</Badge>}>
    {notScored ? <p className="empty-note">This day could not be scored because an input is missing, so there is no meaningful risk score for it.</p> : <>
    <div className="risk-summary">
      <div className={`risk-score text-${riskTone(risk.level)}`} role="img" aria-label={`Risk ${fmtRiskScore(risk.score)} out of 100, ${risk.level}`}><strong>{fmtRiskScore(risk.score)}</strong><span>/ 100</span></div>
      <div><p className="risk-basis">{BASIS_TEXT[risk.basis] ?? risk.basis}</p><p className="risk-sub">The score is the sum of the contributions below. It is a transparent score, not a probability.</p>
        {typeof risk.max_reachable === 'number' && risk.max_reachable < 100 && <p className="risk-sub">Without news the highest possible score is {fmtRiskScore(risk.max_reachable)}{risk.max_reachable_level ? ` (${risk.max_reachable_level})` : ''}.</p>}</div>
    </div>
    <div className="risk-stack" aria-hidden="true">{parts.map((c) => <span key={c.name} className={`seg seg-${c.index % 6}`} style={{ width: `${c.contribution}%` }} title={`${c.name}: ${c.contribution.toFixed(1)}`} />)}</div>
    <table className="data-table risk-table"><caption className="sr-only">Contribution of each component to the risk score</caption>
      <thead><tr><th scope="col">Component</th><th scope="col">Value</th><th scope="col">Weight</th><th scope="col">Contribution</th></tr></thead>
      <tbody>{risk.components.map((c, index) => <tr key={c.name} className={c.available ? '' : 'is-unavailable'}><th scope="row" title={c.description}><i className={`swatch seg-${index % 6}`} aria-hidden="true" />{c.name}</th>
        <td>{c.available ? c.value?.toFixed(2) : 'n/a'}</td><td>{(c.weight * c.gate).toFixed(2)}{c.gate !== 1 && <small className="weight-gate">{c.weight.toFixed(2)} × score {c.gate.toFixed(2)}</small>}</td>
        <td><span className="contribution"><i aria-hidden="true"><b style={{ width: `${(c.contribution / max) * 100}%` }} /></i>{c.contribution.toFixed(1)}</span></td></tr>)}</tbody></table>
    <p className="note">Contribution = value × weight × 100. News terms count only as much as the day is unusual, so their weight is multiplied by the anomaly score. Weights are uncalibrated defaults. {risk.disclaimer}</p></>}
  </Panel>
}
