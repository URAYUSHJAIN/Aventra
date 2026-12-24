import { describe, expect, it } from 'vitest'
import { ALERT_ONLY_DAY, demoWithAdaptive } from '../test/fixtures/adaptive'
import type { AdaptiveReady, ContributingFeature, Intelligence, TriggerName, VerdictState } from '../types/api'
import { movesSentence, verdictWords } from './verdict'

const feature = (name: string, value: number, robust_z: number, baseline_median = 0): ContributingFeature => ({ feature: name, label: name, value, baseline_median, robust_z } as ContributingFeature)
const words = (data: Intelligence) => verdictWords(data, data.current_assessment.trading_date, data.current_assessment, null)

/** The latest day in a given backend state. */
function latest(state: VerdictState, { score, limit = 0.41, regime = 'normal', triggers = [], features = [] }: { score: number; limit?: number; regime?: string; triggers?: TriggerName[]; features?: ContributingFeature[] }) {
  const data = demoWithAdaptive((b) => ({ ...b, verdict: { ...b.verdict, state, headline: `API headline for ${state}` }, regime: { ...b.regime, label: regime } as AdaptiveReady['regime'], current: { ...b.current, in_progress: false, score, limit, triggers } }))
  Object.assign(data.current_assessment.anomaly, { anomaly_score: score, is_anomaly: triggers.includes('fixed_threshold'), contributing_features: features })
  if (data.escalation) data.escalation.alerts = []
  data.current_assessment.escalation = null
  return data
}

describe('movesSentence', () => {
  it('joins what the price did and how far that is from usual', () => {
    expect(movesSentence([feature('range_pct', 0.111, 4.4, 0.03), feature('return_1', 0.0663, 4.2)], 'price')).toBe('Price moved +6.6% and swung 11% in the day, both far more than usual.')
    expect(movesSentence([feature('return_1', -0.0019, 2.1)], 'nav')).toBe('The fund’s value moved -0.19%, more than usual.')
    expect(movesSentence([feature('return_1', 0.05, 5), feature('drawdown', -0.04, 2.5, -0.01)], 'price')).toBe('Price moved +5.0%, far more than usual, and was 4.0% below its peak, more than usual.')
    expect(movesSentence([], 'price')).toBeNull()
  })
})

describe('verdictWords', () => {
  const moved = [feature('return_1', 0.0663, 4.2)]
  it.each<[VerdictState, Parameters<typeof latest>[1], string, RegExp]>([
    ['calm_usual', { score: 0.1 }, 'positive', /stays below this asset’s own limit of 0\.41, so there is no alert\./],
    ['turbulent_usual', { score: 0.1, regime: 'turbulent', features: moved }, 'warning', /not enough to raise an alert: the last 20 days have been volatile/],
    ['calm_unusual', { score: 0.5, triggers: ['adaptive_limit'], features: moved }, 'elevated', /above this asset’s own limit of 0\.41\. The fixed limit of 0\.65 would have missed it\./],
    ['turbulent_unusual', { score: 0.8, regime: 'turbulent', triggers: ['adaptive_limit', 'fixed_threshold'], features: moved }, 'negative', /above both this asset’s own limit of 0\.41 and the fixed limit of 0\.65\./],
    ['flagged_fixed_only', { score: 0.7, limit: 0.8, triggers: ['fixed_threshold'], features: moved }, 'elevated', /above the fixed limit of 0\.65, but below this asset’s own limit of 0\.80/],
    ['escalation_alert', { score: 0.2, triggers: ['escalation'] }, 'elevated', /stays below its limit, but a build-up of .* reached the limit for build-ups\./],
  ])('explains the state %s', (state, input, _tone, reason) => {
    const result = words(latest(state, input))
    expect(result.state).toBe(state)
    expect(result.headline).toBe(`API headline for ${state}`)      // the API's own headline stays
    expect(result.reason).toMatch(reason)
    expect(result.reason).not.toMatch(/because|caused/i)
  })

  it('gives no verdict and no reassurance when the day was not scored', () => {
    const data = latest('not_scored', { score: 0 })
    data.current_assessment.anomaly.score_status = 'not_scored'
    expect(words(data).reason).toMatch(/has no verdict\. That does not mean it was normal\./)
  })

  it.each<[TriggerName, VerdictState]>([['adaptive_limit', 'calm_unusual'], ['deviation_consensus', 'calm_unusual'], ['fixed_threshold', 'flagged_fixed_only'], ['escalation', 'escalation_alert']])('never calls a day usual that raised an alert by %s, also in older results', (trigger, state) => {
    const result = words(latest('calm_usual', { score: 0.5, triggers: [trigger] }))
    expect(result.state).toBe(state)
    expect(result.headline).not.toMatch(/API headline|Nothing unusual/)
  })

  it('says that the own limit is missing and why', () => {
    const data = demoWithAdaptive()
    data.adaptive = { status: 'insufficient_history', reason: 'x', verdict: (data.adaptive as AdaptiveReady).verdict } as unknown as Intelligence['adaptive']
    const result = words(data)
    expect(result.state).toBe('below_fixed_only')
    expect(result.reason).toContain('own limit is not available: there are not enough earlier days.')
  })

  it('names the main parts of the score on an alert day without a stored assessment', () => {
    const data = demoWithAdaptive(), alert = (data.adaptive as AdaptiveReady).alerts.find((a) => a.trading_date === ALERT_ONLY_DAY)!
    expect(verdictWords(data, ALERT_ONLY_DAY, null, alert).reason).toMatch(/^Price return \(35%\) and intraday range \(32%\) count most in the day’s score\./)
  })

  it('gives the run outside the normal region and says that it is not an alert', () => {
    const data = latest('calm_usual', { score: 0.1 }), block = data.adaptive as AdaptiveReady
    block.series = block.series.map((d, i, all) => ({ ...d, x: 6, y: 5, outside: i >= all.length - 2 }))
    expect(words(data).outside).toMatch(/^On the behaviour map it has been outside .*2 .*This alone is not an alert\.$/)
    block.series = block.series.map((d) => ({ ...d, outside: false }))
    expect(words(data).outside).toBeNull()
  })

  it('does not repeat a long fund name in the headline', () => {
    const data = latest('calm_usual', { score: 0.1 }), name = 'Parag Parikh Flexi Cap Fund - Direct Plan Growth'
    Object.assign(data.asset, { name, asset_class: 'mutual_fund' });
    (data.adaptive as AdaptiveReady).verdict.headline = `Nothing unusual: ${name} is behaving normally.`
    expect(words(data).headline).toBe('Nothing unusual: this fund is behaving normally.')
  })
})
