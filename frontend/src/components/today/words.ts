import type { TodayRow, TriggerName } from '../../types/api'

/** Labels of ml/adaptive/attribution.py and ml/anomaly/explain.py in plain words. An unknown label is shown as it is. */
const DRIVER: Record<string, string> = {
  'Price return': 'the price move', 'Daily return': 'the price move', 'Trading volume': 'trading volume', '20-period volatility': 'the size of recent daily moves', 'Intraday range': 'the swing within the day',
  'Opening gap': 'the gap at the open', 'Return vs benchmark': 'the move against its benchmark', 'Return relative to the benchmark': 'the move against its benchmark', 'Trend and momentum': 'the distance from its recent trend',
  'Drawdown from peak': 'the distance from its peak', 'Distance from 20-period mean': 'the distance from its 20-day average', 'Yield change': 'the change of the yield',
  'Yield-change volatility': 'the size of recent yield changes', 'Yield versus 20-period mean': 'the distance from its 20-day average',
}
const SIGNAL: Record<TriggerName, string> = { adaptive_limit: 'own limit', fixed_threshold: 'fixed limit', deviation_consensus: 'deviation metrics', escalation: 'build-up over days' }

/** Without a signal the score is small, so a share of it ("100 %") would sound more important than it is and is left out. */
export function driverText({ driver, triggers }: Pick<TodayRow, 'driver' | 'triggers'>) {
  const what = driver && (DRIVER[driver.label] ?? driver.label.toLowerCase())
  if (!triggers.length) return what ? `Largest part of the score: ${what}` : 'Nothing stood out'
  return what ? `Mainly ${what}${driver.percent === null ? '' : ` (${Math.round(driver.percent)}\u00a0%)`}` : 'No main driver stored'
}

export const signalText = (triggers: TriggerName[]) => triggers.map((t) => SIGNAL[t] ?? t).join(', ')

export const missedText = ({ freshness: { missed_sessions: missed } }: Pick<TodayRow, 'freshness'>) => (missed ? `${missed} day${missed === 1 ? '' : 's'} missing` : 'date unknown')
