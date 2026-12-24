import { apiGet } from './apiClient'
import type { ReplayDetail, ReplayList } from '../types/api'

export const getReplays = (signal?: AbortSignal) => apiGet<ReplayList>('/api/event-replays', { signal })

export const getReplay = (eventId: string, signal?: AbortSignal) => apiGet<ReplayDetail>(`/api/event-replays/${encodeURIComponent(eventId)}`, { signal })
