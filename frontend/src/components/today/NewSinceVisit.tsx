import { useApiResource } from '../../hooks/useApiResource'
import { getAlerts } from '../../services/alertsApi'
import { fmtDate, fmtDateTime } from '../../utils/format'
import { alertDayHref } from '../adaptive/AlertCard'
import { ErrorState } from '../intelligence/StateViews'

const LIMIT = 100      // the most the API returns
const SHOWN = 5

/** Alerts of the watched assets that were first stored after the previous visit. */
export function NewSinceVisit({ watched, since }: { watched: string[]; since: string | null }) {
  const active = since !== null && watched.length > 0
  const { state, reload } = useApiResource((signal) => (active ? getAlerts({ limit: LIMIT, signal }) : Promise.resolve(null)), [active])
  if (watched.length === 0) return <p className="note">Star an asset to see here what is new for it at your next visit. The choice stays in this browser.</p>
  if (since === null) return <p className="note">New alerts of your {watched.length === 1 ? 'watched asset' : `${watched.length} watched assets`} will be listed here from your next visit on.</p>
  if (state.status === 'error') return <ErrorState message={state.error} onRetry={reload} />
  if (!state.data) return <p className="note" role="status">Looking for new alerts…</p>
  const { alerts } = state.data
  // The API sends the alerts of the latest days first. A full answer may have left out older ones, so it cannot prove that there is nothing more.
  const found = alerts.filter((a) => watched.includes(a.instrument_id) && !a.withdrawn && Date.parse(a.first_seen_at) > Date.parse(since))
    .sort((a, b) => b.trading_date.localeCompare(a.trading_date) || a.name.localeCompare(b.name))
  const partly = alerts.length >= LIMIT ? ` Only ${LIMIT} stored alerts were checked.` : ''
  if (found.length === 0) return <p className="note" role="status">No new alert for your watched assets since {fmtDateTime(since)}.{partly}</p>
  return <>
    <p className="note" role="status">{found.length} alert{found.length === 1 ? '' : 's'} first stored after {fmtDateTime(since)}.{partly}</p>
    <ul className="today-new">{found.slice(0, SHOWN).map((a) => <li key={a.alert_id}><a href={alertDayHref(a)}><b>{a.name}</b><time dateTime={a.trading_date}>{fmtDate(a.trading_date)}</time><span>{a.triggers.map((t) => t.label).join('; ')}</span></a></li>)}</ul>
    {found.length > SHOWN && <a className="text-link" href="/alerts">All alerts</a>}
  </>
}
