import { apiGetWithStatus } from './apiClient'
import { getIntelligence } from './intelligenceApi'
import type { AnalysisPending, Intelligence } from '../types/api'

/**
 * The analysis without its large series (`?view=summary`), which the home preview does not draw. A server that does not know the
 * parameter returns the full object. While an analysis is still running (202), the usual polling takes over.
 */
export async function getIntelligenceSummary(id: string, signal?: AbortSignal): Promise<Intelligence> {
  const response = await apiGetWithStatus<Intelligence | AnalysisPending>(`/api/intelligence/${encodeURIComponent(id)}?view=summary`, { signal, timeoutMs: 60_000 })
  return response.status === 202 ? getIntelligence(id, { signal }) : (response.data as Intelligence)
}
