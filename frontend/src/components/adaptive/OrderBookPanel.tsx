import { useCallback, useEffect, useRef, useState } from 'react'
import { Radio } from 'lucide-react'
import type { OrderbookBaseline, OrderbookCapture, OrderbookIndicator, OrderbookSummary, SidePair } from '../../types/api'
import { useApiResource } from '../../hooks/useApiResource'
import { ApiError } from '../../services/apiClient'
import { getCapture, getOrderbook, startCapture } from '../../services/orderbookApi'
import { fmtCompact, fmtDateTime, fmtPctAbs, fmtScore, fmtSigned } from '../../utils/format'
import { Badge, type Tone } from '../common/Badge'
import { Panel } from '../common/Panel'
import { ErrorState, LoadingState } from '../intelligence/StateViews'
import { NotValidatedBadge } from './common'

const POLL_MS = 1_000
const MAX_FAILED_POLLS = 5
const TELL_AFTER = 2      // one failed poll can be a hiccup
const VENUE: Record<string, string> = { binance: 'Binance', coinbase: 'Coinbase' }
const INDICATOR: Record<OrderbookIndicator['state'], { text: string; tone: Tone }> = { not_seen: { text: 'Not seen', tone: 'neutral' }, pattern_seen: { text: 'Pattern seen', tone: 'neutral' }, not_evaluated: { text: 'Not evaluated', tone: 'neutral' } }
const total = (pair: SidePair | null | undefined) => (pair && pair.bid !== null && pair.ask !== null ? pair.bid + pair.ask : null)
/** Missing figures are named as missing, never shown as 0. */
const reading = (value: number | null | undefined, format: (v: number) => string, sampled: boolean) => (typeof value === 'number' ? format(value) : sampled ? 'not measured in this mode' : 'n/a')

/** Every figure says whether it was measured or estimated. */
function Kind({ kind }: { kind: 'measured' | 'estimate' }) { return <em className={`kind kind-${kind}`}>{kind === 'estimate' ? 'approximate estimate' : kind}</em> }
function Figure({ label, value, sub, kind = 'measured' }: { label: string; value: string; sub?: string; kind?: 'measured' | 'estimate' }) {
  return <div className={`ob-figure${/^not measured/.test(value) ? ' is-missing' : ''}`}><span>{label} <Kind kind={kind} /></span><strong>{value}</strong>{sub && <small>{sub}</small>}</div>
}

function Baseline({ baseline }: { baseline: OrderbookBaseline }) {
  if (baseline.status !== 'ok') return <p className="note">No comparison with earlier captures yet: {baseline.have} of {baseline.need} earlier captures stored for this instrument.</p>
  const z = Object.entries(baseline.z ?? {}).filter(([, v]) => v !== null)
  return z.length ? <p className="note">Compared with earlier captures of this instrument (robust z): {z.map(([k, v]) => `${k.replace(/_estimate$/, '').replace(/_bps_median$/, '').replace(/_/g, ' ')} ${fmtSigned(v, 1)}`).join(' · ')}.</p> : null
}

function Summary({ summary, sampled }: { summary: OrderbookSummary; sampled: boolean }) {
  return <>
    <h3>Whole capture</h3>
    <div className="ob-figures">
      <Figure label="Median spread" value={reading(summary.spread_bps_median, (v) => `${v.toFixed(3)} bp`, sampled)} />
      <Figure label="Mean imbalance" value={fmtSigned(summary.imbalance_mean)} sub="−1 all sellers, +1 all buyers" />
      <Figure label="Updates per second" value={reading(summary.updates_per_second, fmtCompact, sampled)} />
      <Figure label="Traded" value={reading(summary.traded_notional, fmtCompact, sampled)} sub="in quote currency" />
      <Figure label="Removed quotes" value={reading(summary.removed_notional, fmtCompact, sampled)} sub="in quote currency" />
      <Figure label="Cancelled" kind="estimate" value={reading(summary.cancelled_notional_estimate, fmtCompact, sampled)} sub="removed minus traded" />
      <Figure label="Cancelled per traded" kind="estimate" value={reading(summary.cancel_to_fill_estimate, (v) => `${fmtCompact(v)}×`, sampled)} sub={summary.cancel_to_fill_estimate === null && !sampled ? 'no trades in this capture' : undefined} />
      <Figure label="Share of removals cancelled" kind="estimate" value={reading(summary.cancel_share_estimate, (v) => fmtPctAbs(v, 1), sampled)} />
    </div>
    <p className="note">Cancelled amounts are approximate: removed quotes minus trades. They can be too high or too low, because the feed has no order numbers and trades cannot be matched to updates exactly.</p>
    <Baseline baseline={summary.baseline} />
  </>
}

/** `followed`: captured while this page was open, so its progress bar stays and shows where it ended. */
function CaptureView({ capture, followed, reconnecting }: { capture: OrderbookCapture; followed: boolean; reconnecting: boolean }) {
  const running = capture.status === 'running'
  const elapsed = capture.status === 'done' ? capture.seconds : Math.min(capture.seconds, capture.elapsed)
  const sampled = capture.mode === 'sampled_snapshots'
  const imbalance = capture.latest?.imbalance ?? null
  const second = capture.series[capture.series.length - 1]
  const removed = total(second?.removed), traded = total(second?.traded), added = total(second?.added)
  const peak = Math.max(1, ...capture.series.flatMap((s) => [total(s.removed) ?? 0, total(s.traded) ?? 0, total(s.added) ?? 0]))
  return <div className="ob-capture">
    {capture.simulation && <p className="state-inline is-error">Simulated data for testing. Not a real market.</p>}
    <div className="ob-status" role="status">
      <Badge tone={running ? reconnecting ? 'warning' : 'info' : capture.status === 'done' ? 'positive' : capture.status === 'partial' ? 'warning' : 'negative'}>{running ? reconnecting ? 'Reconnecting' : 'Capturing' : capture.status === 'done' ? 'Finished' : capture.status === 'partial' ? 'Stopped early' : 'Failed'}</Badge>
      <span>{VENUE[capture.venue] ?? capture.venue} {capture.symbol} · {capture.mode === 'stream' ? 'live stream' : 'sampled snapshots, not a stream'} · started {fmtDateTime(capture.started_at)}</span>
    </div>
    {(running || followed) && <div className={`ob-progress is-${capture.status}`} role="progressbar" aria-label="Capture progress" aria-valuemin={0} aria-valuemax={capture.seconds} aria-valuenow={Math.round(elapsed)}><b style={{ width: `${(elapsed / (capture.seconds || 1)) * 100}%` }} /></div>}
    {capture.reason && <p className="state-inline">{capture.reason}</p>}
    {capture.latest && <div className="ob-figures">
      <Figure label="Spread" value={reading(capture.latest.spread_bps, (v) => `${v.toFixed(3)} bp`, sampled)} sub={`${capture.latest.bid} / ${capture.latest.ask}`} />
      <Figure label="Imbalance" value={fmtSigned(imbalance)} sub={imbalance === null ? 'no orders to compare near the price' : `${imbalance >= 0 ? 'more buy' : 'more sell'} orders near the price`} />
      <Figure label="Updates in the last second" value={reading(second?.updates, fmtCompact, sampled)} sub={typeof second?.updates_z === 'number' ? `${fmtSigned(second.updates_z, 1)} z in this capture` : undefined} />
      <Figure label="Quote volatility" value={reading(second?.quote_volatility_bps, (v) => `${fmtScore(v)} bp`, sampled)} />
    </div>}
    {second && sampled && <p className="note">Added, removed and traded amounts are not measured in this mode.</p>}
    {second && !sampled && <><h3>Second {second.t}: quotes against trades, in quote currency</h3>
      <ul className="ob-bars">{([['Added quotes', added, 'added'], ['Removed quotes', removed, 'removed'], ['Traded', traded, 'traded']] as const).map(([label, value, key]) => <li key={key}><span>{label} <Kind kind="measured" /></span><i aria-hidden="true"><b className={`ob-${key}`} style={{ width: `${((value ?? 0) / peak) * 100}%` }} /></i><strong>{fmtCompact(value)}</strong></li>)}</ul></>}
    {capture.summary && <div className={followed ? 'ob-summary is-new' : 'ob-summary'}><Summary summary={capture.summary} sampled={sampled} /></div>}
    {capture.indicators.length > 0 && <><h3>Patterns</h3>
      <p className="ob-caption">{capture.caption} Common on busy markets; compare with this pair’s own baseline.</p>
      <ul className="ob-indicators">{capture.indicators.map((ind) => { const state = INDICATOR[ind.state] ?? INDICATOR.not_evaluated; return <li key={ind.name}><div><strong>{ind.label}</strong><Badge tone={state.tone}>{state.text}{ind.count > 0 ? ` · ${ind.count}` : ''}</Badge></div><p>{ind.detail}</p>
        {ind.examples.length > 0 && <ul className="ob-examples">{ind.examples.map((e, i) => <li key={i}>{e.side === 'bid' ? 'Buy' : 'Sell'} side at {e.price}, size {e.size}, there for {e.seconds_alive.toFixed(1)} s, {e.distance_bps.toFixed(1)} bp from the price</li>)}</ul>}</li> })}</ul></>}
    <p className="note">Prices within {capture.band_bps} bp of the middle. {capture.gap_check === 'ok' ? 'No messages were missed.' : capture.gap_check === 'gap' ? 'A gap in the messages ended the capture.' : 'This feed has no message numbers, so gaps cannot be checked.'} {capture.attribution}</p>
  </div>
}

// On-demand look at the live order book of a crypto pair (10 to 60 seconds). Nothing here changes the daily analysis. Mount with `key={instrumentId}`.
export function OrderBookPanel({ instrumentId, id }: { instrumentId: string; id?: string }) {
  const { state, reload } = useApiResource((signal) => getOrderbook(instrumentId, signal), [instrumentId])
  const [capture, setCapture] = useState<OrderbookCapture | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [starting, setStarting] = useState(false)
  const [reconnecting, setReconnecting] = useState(false)
  const [wait, setWait] = useState(0)      // seconds until the server accepts another capture
  const alive = useRef<AbortController | null>(null)

  const follow = useCallback((captureId: string) => {
    alive.current?.abort()
    const controller = new AbortController()
    alive.current = controller
    let failures = 0
    const tick = async () => {
      if (controller.signal.aborted) return
      try {
        const next = await getCapture(captureId, controller.signal)
        if (controller.signal.aborted) return
        failures = 0
        setReconnecting(false)
        setCapture(next)
        if (next.status === 'running') setTimeout(tick, POLL_MS)
      } catch (reason) {
        if (controller.signal.aborted) return
        const lost = reason instanceof ApiError && reason.status === 404
        if (!lost && ++failures < MAX_FAILED_POLLS) { if (failures >= TELL_AFTER) setReconnecting(true); setTimeout(tick, POLL_MS); return }
        setReconnecting(false)
        setCapture(null)
        setError(lost ? 'This capture is no longer available: the server was restarted. Start a new one.' : 'The connection to the capture was lost. Try again.')
      }
    }
    void tick()
  }, [])

  useEffect(() => () => alive.current?.abort(), [])
  const info = state.data
  const activeId = info?.active_capture_id
  useEffect(() => { if (activeId) follow(activeId) }, [activeId, follow])
  useEffect(() => { if (wait <= 0) return; const timer = setTimeout(() => setWait((s) => s - 1), 1_000); return () => clearTimeout(timer) }, [wait])

  const seconds = info?.default_seconds ?? 30
  const start = async () => {
    setStarting(true); setError(null)
    try { const started = await startCapture(instrumentId, seconds); setCapture(started); if (started.status === 'running') follow(started.capture_id) }
    catch (reason) {
      if (reason instanceof ApiError && reason.status === 429 && reason.retryAfter) setWait(Math.ceil(reason.retryAfter))
      setError(reason instanceof Error ? reason.message : 'The capture could not be started.')
    } finally { setStarting(false) }
  }
  const shown = capture ?? info?.last_capture ?? null
  const left = capture?.status === 'running' ? Math.max(0, Math.ceil(capture.seconds - capture.elapsed)) : null
  const busy = starting || capture?.status === 'running'
  return <Panel id={id} className="panel-orderbook" eyebrow="ORDER BOOK" titleId="orderbook-title" title="Live buy and sell orders" aside={<NotValidatedBadge />}>
    {state.status === 'loading' && !info && <LoadingState message="Checking whether an order book is available…" hint={null} />}
    {state.status === 'error' && !info && <ErrorState message={state.error} onRetry={reload} />}
    {info && !info.supported && <p className="empty-note" role="status">{info.reason ?? 'No permitted order-book feed covers this instrument.'}</p>}
    {info?.supported && <>
      <p className="adaptive-lead">Watch the order book of {info.symbol} on {VENUE[info.venue ?? ''] ?? info.venue} for {seconds} seconds: how close buyers and sellers are, and how many quotes are withdrawn without a trade.</p>
      <div className="ob-actions"><button type="button" className="button button-primary button-md" onClick={() => void start()} disabled={busy || wait > 0}><Radio size={15} aria-hidden="true" /> {left !== null ? `Capturing… ${left} s left` : starting ? 'Starting…' : wait > 0 ? `Ready in ${wait} s` : `Start ${seconds}-second capture`}</button>
        {info.mode === 'sampled_snapshots' && <span className="note">Snapshots every few seconds, not a live stream: pattern checks are not evaluated.</span>}</div>
      {error && <p className="state-inline is-error" role="alert">{error}</p>}
      {shown ? <>{!capture && <p className="note">Last capture, from {fmtDateTime(shown.started_at)}:</p>}<CaptureView capture={shown} followed={capture !== null} reconnecting={reconnecting} /></>
        : <p className="empty-note">No capture yet. A capture runs only when you start it; the daily analysis above does not use it.</p>}
      {!shown?.summary && info.baseline && <Baseline baseline={info.baseline} />}
    </>}
  </Panel>
}
