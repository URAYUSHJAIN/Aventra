import { useCallback, useEffect, useRef, useState } from 'react'
import { getAlerts, openAlertStream } from '../services/alertsApi'
import type { MarketAlert } from '../types/api'

export type AlertConnection = 'connecting' | 'live' | 'reconnecting' | 'polling'
const POLL_MS = 30_000
const REOPEN_MS = 1_000      // switching tabs back and forth must not open a stream each time
const LOST_MS = 2_000        // a shorter gap is not worth telling
const MAX_ERRORS = 3      // consecutive stream errors without a `hello` before falling back to polling

/** Newest day first, then the alert that was stored last. */
export const newestFirst = (a: MarketAlert, b: MarketAlert) => b.trading_date.localeCompare(a.trading_date) || b.first_seen_at.localeCompare(a.first_seen_at)
/** A repeated alert replaces the stored copy. */
function merge(current: MarketAlert[], incoming: MarketAlert[]) {
  const byId = new Map(current.map((a) => [a.alert_id, a]))
  incoming.forEach((a) => byId.set(a.alert_id, a))
  return [...byId.values()].sort(newestFirst)
}

// Stored alerts plus the server-sent stream. The stream closes while the tab is hidden and falls back to polling every 30 s when it is refused.
// While `hold` returns true, new alerts wait in `waiting` until `release` is called, so that the text being read does not move.
export function useAlertStream({ limit = 100, hold }: { limit?: number; hold?: () => boolean } = {}) {
  const [alerts, setAlerts] = useState<MarketAlert[]>([])
  const [waiting, setWaiting] = useState<MarketAlert[]>([])
  const [status, setStatus] = useState<'loading' | 'ready' | 'error'>('loading')
  const [error, setError] = useState<string | null>(null)
  const [connection, setConnection] = useState<AlertConnection>('connecting')
  const [fresh, setFresh] = useState<ReadonlySet<string>>(new Set())      // alerts that arrived while the page was open
  const [attempt, setAttempt] = useState(0)
  const held = useRef(new Map<string, MarketAlert>())
  const holding = useRef(hold)
  useEffect(() => { holding.current = hold })

  useEffect(() => {
    const controller = new AbortController()
    let known = new Set<string>()
    let listed = false      // alerts in the first list are not announced as new
    let source: EventSource | null = null
    let timer: ReturnType<typeof setInterval> | undefined
    let reopen: ReturnType<typeof setTimeout> | undefined
    let lost: ReturnType<typeof setTimeout> | undefined
    let errors = 0

    const receive = (incoming: MarketAlert[], announce: boolean) => {
      const unseen = new Set(announce ? incoming.filter((a) => !known.has(a.alert_id) && !a.withdrawn).map((a) => a.alert_id) : [])
      known = new Set([...known, ...incoming.map((a) => a.alert_id)])
      if (unseen.size) setFresh((previous) => new Set([...previous, ...unseen]))
      const wait = unseen.size > 0 && Boolean(holding.current?.())
      const later = incoming.filter((a) => held.current.has(a.alert_id) || (wait && unseen.has(a.alert_id)))
      later.forEach((a) => held.current.set(a.alert_id, a))
      if (later.length) setWaiting([...held.current.values()].sort(newestFirst))
      setAlerts((current) => merge(current, incoming.filter((a) => !later.includes(a))))
    }
    const load = () => getAlerts({ limit, signal: controller.signal })
      .then((data) => { receive(data.alerts, listed); listed = true; setStatus('ready'); setError(null) })
      .catch((reason: unknown) => {
        if (controller.signal.aborted) return
        setError(reason instanceof Error ? reason.message : 'Alerts could not be loaded.')
        setStatus((previous) => (previous === 'ready' ? 'ready' : 'error'))
      })
    const closeStream = () => { source?.close(); source = null }
    const stopPolling = () => { clearInterval(timer); timer = undefined }
    const found = (next: AlertConnection) => { clearTimeout(lost); lost = undefined; setConnection(next) }
    const missing = () => { lost ??= setTimeout(() => setConnection('reconnecting'), LOST_MS) }
    const poll = () => { closeStream(); found('polling'); if (timer === undefined) timer = setInterval(() => void load(), POLL_MS) }
    const connect = () => {
      stopPolling()
      if (typeof EventSource === 'undefined') { poll(); return }
      closeStream()
      errors = 0
      const stream = source = openAlertStream()
      stream.addEventListener('hello', () => { errors = 0; found('live'); void load() })      // catches alerts stored while no connection was open
      stream.addEventListener('alert', (event) => { try { receive([JSON.parse((event as MessageEvent<string>).data) as MarketAlert], true) } catch { /* ignore a malformed message; the next list request corrects it */ } })
      stream.addEventListener('bye', () => { missing(); closeStream(); clearTimeout(reopen); reopen = setTimeout(connect, REOPEN_MS) })      // the server ends every stream after two minutes
      stream.onerror = () => { if (source !== stream) return; if (stream.readyState === EventSource.CLOSED || ++errors >= MAX_ERRORS) poll(); else missing() }
    }
    const onVisibility = () => {
      clearTimeout(reopen)
      if (document.hidden) { closeStream(); stopPolling(); clearTimeout(lost); lost = undefined; return }
      missing()
      reopen = setTimeout(() => { void load(); connect() }, REOPEN_MS)
    }
    void load()
    if (!document.hidden) connect()
    document.addEventListener('visibilitychange', onVisibility)
    return () => { controller.abort(); clearTimeout(reopen); clearTimeout(lost); closeStream(); stopPolling(); document.removeEventListener('visibilitychange', onVisibility) }
  }, [limit, attempt])

  const retry = useCallback(() => { setStatus('loading'); setError(null); setAttempt((n) => n + 1) }, [])
  /** Puts the waiting alerts into the list and returns them, newest first. */
  const release = useCallback(() => {
    const items = [...held.current.values()].sort(newestFirst)
    held.current.clear()
    setWaiting([])
    setAlerts((current) => merge(current, items))
    return items
  }, [])
  /** Ends the "new" mark of an alert that has been read. */
  const settle = useCallback((id: string) => setFresh((previous) => new Set([...previous].filter((x) => x !== id))), [])
  return { alerts, waiting, status, error, connection, fresh, retry, release, settle }
}
