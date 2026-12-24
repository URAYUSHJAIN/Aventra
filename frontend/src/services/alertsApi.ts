import { apiBaseUrl, apiGet } from './apiClient'
import type { AlertList, MarketAlert } from '../types/api'

export const getAlerts = ({ instrument, limit = 20, signal }: { instrument?: string; limit?: number; signal?: AbortSignal } = {}) =>
  apiGet<AlertList>(`/api/alerts?${new URLSearchParams({ ...(instrument ? { instrument } : {}), limit: String(limit) })}`, { signal })

export const getAlert = (alertId: string, signal?: AbortSignal) => apiGet<MarketAlert>(`/api/alerts/${encodeURIComponent(alertId)}`, { signal })

/** Server-sent events: `hello`, `alert`, `bye`. Opened only by hooks/useAlertStream.ts. */
export const openAlertStream = () => new EventSource(`${apiBaseUrl}/api/alerts/stream`)
