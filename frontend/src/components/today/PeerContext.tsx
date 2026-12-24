import { useApiResource } from '../../hooks/useApiResource'
import { getPeers } from '../../services/todayApi'

/** One line: was only this asset unusual on the day, or many of its class? It compares stored results and says nothing about the reason. */
export function PeerContext({ instrumentId, day }: { instrumentId: string; day: string }) {
  const { state } = useApiResource((signal) => getPeers(instrumentId, day, signal), [instrumentId, day])
  if (state.status === 'loading') return <p className="peer-context is-loading" role="status">Comparing with other analysed assets…</p>
  if (state.status === 'error') return <p className="peer-context" role="status">The comparison with other assets is unavailable.</p>
  const { status, sentence, limits, definition } = state.data
  return <p className="peer-context" title={status === 'ok' ? `${definition} A wider move is mentioned from ${Math.round(limits.wide_share * 100)} % of the assets. This limit is not validated.` : undefined}>
    {sentence}{status === 'ok' && <small> Simple count, not validated.</small>}
  </p>
}
