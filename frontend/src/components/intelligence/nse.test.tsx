import { afterEach, describe, expect, it } from 'vitest'
import { cleanup, render, screen } from '@testing-library/react'
import { demoWithAdaptive } from '../../test/fixtures/adaptive'
import type { CorporateAction, Intelligence } from '../../types/api'
import { AnomalyPanel } from './AnomalyPanel'
import { EvidenceChain } from './EvidenceChain'

const action = (treatment: CorporateAction['treatment'], description: string): CorporateAction => ({ date: '2026-12-31', type: 'OTHER', purpose: 'Demerger', treatment, factor: null, description })
/** A result whose data source does not allow fitting a model (ml/config.py UNTRAINED_PROVIDERS). */
const withoutForest = (actions: CorporateAction[] = [], scored = true): Intelligence => {
  const data = demoWithAdaptive(), current = data.current_assessment
  return { ...data, models: { ...data.models, isolation_forest: { status: 'not_permitted', reason: 'terms' } },
    current_assessment: { ...current, corporate_actions: actions, anomaly: { ...current.anomaly, score_status: scored ? 'scored' : 'not_scored', scores: { ...current.anomaly.scores, isolation_forest: null } } } }
}
const show = (data: Intelligence) => render(<AnomalyPanel data={data} focus={data.current_assessment} date={data.current_assessment.trading_date} />)

describe('results from a source that does not allow model fitting', () => {
  afterEach(cleanup)

  it('leaves the Isolation Forest out and says why', () => {
    show(withoutForest())
    expect(screen.queryByText('Isolation Forest')).toBeNull()
    expect(screen.getByText(/Isolation Forest is not used: the terms of this data source/)).toBeTruthy()
    expect(screen.getByText('1.00 when both give the same score')).toBeTruthy()
  })

  it('keeps the Isolation Forest for every other source', () => {
    show(demoWithAdaptive())
    expect(screen.getByText('Isolation Forest')).toBeTruthy()
    expect(screen.getByText('1.00 when all three give the same score')).toBeTruthy()
  })

  it('explains a day that is not scored because of a demerger', () => {
    show(withoutForest([action('estimated', 'Demerger: the price is not comparable.')], false))
    expect(screen.getByText('This day is not scored because its price cannot be compared with the day before.')).toBeTruthy()
    expect(screen.getByText('Demerger: the price is not comparable.')).toBeTruthy()
  })

  it('shows a corporate action in the event stage of the evidence chain', () => {
    const { current_assessment: current } = demoWithAdaptive()
    render(<EvidenceChain assessment={{ ...current, evidence: [{ timestamp: current.anomaly.timestamp, type: 'corporate_action', signal: 'DIVIDEND', description: 'Dividend of Rs 5 per share.', value: null, source: 'market:nse_mcp', gap_minutes_from_previous: null }] }} />)
    expect(screen.getByText('Dividend of Rs 5 per share.').closest('.chain-stage')?.className).toContain('stage-news')
    expect(screen.getByText('corporate action')).toBeTruthy()
  })
})
