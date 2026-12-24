import { useEffect, useState } from 'react'
import { AlertTriangle, Database, Inbox, Loader2, RefreshCw } from 'lucide-react'
import type { DataSource, ProviderAttempt } from '../../types/api'
import { docUrl } from '../../data/project'
import { ApiError, DATA_UNAVAILABLE } from '../../services/apiClient'
import { fmtDateTime } from '../../utils/format'
import { Button } from '../common/Button'

const HINT_DELAY_MS = 5_000      // stored results answer at once; only a long wait needs an explanation

export function LoadingState({ message = 'Running the Aventra pipeline…', hint = 'First analysis of an asset can take up to a minute while models load.' }: { message?: string; hint?: string | null }) {
  const [slow, setSlow] = useState(false)
  useEffect(() => { const timer = setTimeout(() => setSlow(true), HINT_DELAY_MS); return () => clearTimeout(timer) }, [])
  return <div className="state state-loading" role="status"><Loader2 size={18} className="spinning" aria-hidden="true" /><span>{message}</span>{hint && slow && <small>{hint}</small>}</div>
}

// `retrying`: keep the message in place while the retry runs (see `retrying` in useApiResource).
function RetryButton({ onRetry, retrying = false }: { onRetry: () => void; retrying?: boolean }) {
  return <button type="button" className="chip-button" onClick={() => { if (!retrying) onRetry() }} aria-disabled={retrying || undefined}><RefreshCw size={13} className={retrying ? 'spinning' : ''} aria-hidden="true" /> {retrying ? 'Trying again…' : 'Try again'}</button>
}

export function ErrorState({ message, onRetry, retrying }: { message: string; onRetry?: () => void; retrying?: boolean }) {
  return <div className="state state-error" role="alert"><AlertTriangle size={18} aria-hidden="true" /><span>{message}</span>{onRetry && <RetryButton onRetry={onRetry} retrying={retrying} />}</div>
}

export function EmptyState({ message }: { message: string }) {
  return <p className="empty-note"><Inbox size={14} aria-hidden="true" /> {message}</p>
}

export function SourceBadge({ source, label }: { source: DataSource; label?: string }) {
  const kind = source.is_demo ? 'demo' : source.stale ? 'stale' : 'live'
  const text = source.is_demo ? 'DEMO · SYNTHETIC DATA' : source.stale ? 'STORED DATA · PROVIDER UNAVAILABLE' : 'LIVE PROVIDER DATA'
  return <span className={`source-badge source-${kind}`} title={`${source.provider} · fetched ${fmtDateTime(source.fetched_at)}`}><Database size={11} aria-hidden="true" /> {label ? `${label}: ` : ''}{text}</span>
}

const STATE_TITLES: Record<string, string> = {
  INSTRUMENT_NOT_FOUND: 'Instrument not found',
  INVALID_INSTRUMENT_ID: 'Invalid instrument ID',
  NO_PROVIDER_FOR_ASSET: 'No supported data provider for this asset',
  PROVIDER_UNAVAILABLE: 'Data provider unavailable',
  RATE_LIMITED: 'Data provider rate limit reached',
  INSUFFICIENT_HISTORY: 'Insufficient history for analysis',
  INSUFFICIENT_SOURCE_DATA: 'Insufficient source data',
  ANALYSIS_FAILED: 'Analysis failed',
}

const NO_RETRY = new Set(['INSTRUMENT_NOT_FOUND', 'INVALID_INSTRUMENT_ID', 'NO_PROVIDER_FOR_ASSET'])
const PROVIDER_LABEL: Record<string, string> = { upstox: 'Upstox', alpha_vantage: 'Alpha Vantage', fred: 'FRED', coingecko: 'CoinGecko' }
// Instruments that need no provider key, offered as a way on.
const ALTERNATIVES: Array<[string, string]> = [['Try Bitcoin', 'CRYPTO:BTC-USDT'], ['Try US dollar / rupee', 'FX:USDINR'], ['Try a mutual fund', 'MF-IN:122639']]

function TechnicalDetails({ code, attempts }: { code: string; attempts: ProviderAttempt[] }) {
  if (attempts.length === 0) return null
  return <details className="disclosure state-details"><summary>Technical details</summary>
    <p>{DATA_UNAVAILABLE} (<code>{code}</code>)</p>
    <ul className="provider-attempts">{attempts.map((a, i) => <li key={i}><code>{a.provider}</code>: {a.status}{a.reason ? ` (${a.reason})` : ''}{a.detail ? `: ${a.detail}` : ''}</li>)}</ul>
  </details>
}

// Typed data-availability answer: Aventra never substitutes synthetic or guessed values. `subject` is the asset's name when the caller knows it.
export function DataUnavailableState({ error, message, onRetry, retrying, subject }: { error?: unknown; message: string; onRetry?: () => void; retrying?: boolean; subject?: string }) {
  const typed = error instanceof ApiError && error.code ? error : null
  if (!typed || !(typed.code! in STATE_TITLES)) return <ErrorState message={message} onRetry={onRetry} retrying={retrying} />
  if (typed.attempts.length > 0 && typed.attempts.every((a) => a.reason === 'missing_credentials')) {      // a retry cannot help: only the server's owner can add a key
    const providers = [...new Set(typed.attempts.map((a) => PROVIDER_LABEL[a.provider] ?? a.provider))].join(' or ')
    return <div className="state state-unavailable" role="alert" data-code={typed.code}>
      <AlertTriangle size={18} aria-hidden="true" />
      <strong>We can’t show {subject ?? 'this asset'} yet</strong>
      <p className="state-body">Its data needs a key ({providers}) that this server does not have. Nothing is estimated or made up.</p>
      <div className="state-actions">{ALTERNATIVES.map(([label, id]) => <Button key={id} variant="secondary" href={`/intelligence?id=${encodeURIComponent(id)}`}>{label}</Button>)}
        <a className="text-link" href={docUrl('06_DATA_SOURCES_AND_PROVIDERS.md')} target="_blank" rel="noreferrer">How to add a key</a></div>
      <TechnicalDetails code={typed.code!} attempts={typed.attempts} />
    </div>
  }
  return <div className="state state-unavailable" role="alert" data-code={typed.code}>
    <AlertTriangle size={18} aria-hidden="true" />
    <strong>{DATA_UNAVAILABLE}</strong>
    <span>{STATE_TITLES[typed.code!]}: {message.replace(/^Data unavailable \/ insufficient source data[.:]?\s*/i, '')}</span>
    {onRetry && !NO_RETRY.has(typed.code!) && <RetryButton onRetry={onRetry} retrying={retrying} />}
    <TechnicalDetails code={typed.code!} attempts={typed.attempts} />
  </div>
}
