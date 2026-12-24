import { apiGet } from './apiClient'
import type { PeerComparison, TodayList } from '../types/api'

export const getToday = (signal?: AbortSignal) => apiGet<TodayList>('/api/today', { signal })

export const getPeers = (instrumentId: string, day: string, signal?: AbortSignal) =>
  apiGet<PeerComparison>(`/api/today/peers/${encodeURIComponent(instrumentId)}?${new URLSearchParams({ day })}`, { signal })
