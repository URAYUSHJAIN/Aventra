import { apiGet } from './apiClient'
import type { CompanyFamily, CompanyOfInstrument, CompanySearch } from '../types/api'

// The first request for a company asks the public register several times, so it may take longer than a normal request.
const TIMEOUT = { timeoutMs: 75_000, retries: 0 }

export const searchCompanies = (query: string, signal?: AbortSignal) => apiGet<CompanySearch>(`/api/companies/search?${new URLSearchParams({ q: query })}`, { signal, ...TIMEOUT })

export const getCompanyFamily = (lei: string, signal?: AbortSignal) => apiGet<CompanyFamily>(`/api/companies/${encodeURIComponent(lei)}`, { signal, ...TIMEOUT })

export const getCompanyOfInstrument = (instrumentId: string, signal?: AbortSignal) => apiGet<CompanyOfInstrument>(`/api/companies/by-instrument/${encodeURIComponent(instrumentId)}`, { signal, ...TIMEOUT })
