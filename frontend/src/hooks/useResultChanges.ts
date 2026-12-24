import { useEffect, useRef, useState } from 'react'
import type { Intelligence } from '../types/api'
import { fmtBp, fmtDate, fmtLevel, fmtPct, fmtPctAbs, fmtRiskScore, fmtScore } from '../utils/format'

export type FigureKey = 'close' | 'change' | 'volatility' | 'behaviour' | 'score' | 'limit' | 'risk'
export interface ResultChanges { runId: string; was: Partial<Record<FigureKey, string>>; latestDay: string | null }

/** The headline figures as the page shows them, so "changed" means visibly changed. */
export function figures(data: Intelligence): Record<FigureKey, string> {
  const { market: { latest }, capabilities: { value_kind: kind }, asset, current_assessment: current } = data
  const notScored = current.anomaly.score_status === 'not_scored'
  return {
    close: fmtLevel(latest.close, kind, asset.currency), change: kind === 'yield' ? fmtBp(latest.change_bp) : fmtPct(latest.return_1), volatility: kind === 'yield' ? 'n/a' : fmtPctAbs(latest.volatility_20),
    behaviour: fmtScore(data.fingerprint.score), score: notScored ? 'n/a' : fmtScore(current.anomaly.anomaly_score), limit: data.adaptive?.status === 'ok' ? fmtScore(data.adaptive.current.limit) : 'n/a',
    risk: notScored ? 'n/a' : fmtRiskScore(current.risk.score),
  }
}

/** What is different from the previous run of the same instrument on this page. Null before there is something to compare. */
export function useResultChanges(data: Intelligence | undefined): ResultChanges | null {
  const seen = useRef<Intelligence | undefined>(undefined)
  const [changes, setChanges] = useState<ResultChanges | null>(null)
  useEffect(() => {
    if (!data) return
    const before = seen.current
    seen.current = data
    if (!before || before.instrument_id !== data.instrument_id) { setChanges(null); return }
    if (before.run_id === data.run_id) return
    const old = figures(before), now = figures(data)
    const day = data.current_assessment.trading_date
    setChanges({ runId: data.run_id, was: Object.fromEntries((Object.keys(now) as FigureKey[]).filter((k) => now[k] !== old[k]).map((k) => [k, old[k]])), latestDay: before.current_assessment.trading_date === day ? null : day })
  }, [data])
  return data && changes?.runId === data.run_id ? changes : null
}

const NAMES: Record<FigureKey, string> = { close: 'latest value', change: 'daily change', volatility: 'volatility', behaviour: 'behaviour deviation', score: 'anomaly score', limit: 'own limit', risk: 'risk score' }
/** One sentence for the status line; screen readers hear this and not each number. */
export function changesText({ was, latestDay }: ResultChanges, requested: boolean) {
  const start = `${requested ? 'Re-run' : 'New analysis'} finished.`, keys = Object.keys(was) as FigureKey[]
  const day = latestDay ? ` The latest day is now ${fmtDate(latestDay)}.` : ''
  return keys.length === 0 ? `${start}${day} No values changed.` : `${start}${day} Changed: ${keys.map((k) => NAMES[k]).join(', ')}.`
}
