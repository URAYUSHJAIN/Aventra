import { apiGet, apiPost } from './apiClient'
import type { OrderbookCapture, OrderbookInfo } from '../types/api'

const encode = encodeURIComponent

export const getOrderbook = (instrumentId: string, signal?: AbortSignal) => apiGet<OrderbookInfo>(`/api/orderbook/${encode(instrumentId)}`, { signal })
/** Starts a capture, or joins the one already running for this instrument. */
export const startCapture = (instrumentId: string, seconds: number, signal?: AbortSignal) => apiPost<OrderbookCapture>(`/api/orderbook/${encode(instrumentId)}/captures`, { seconds }, { signal })
export const getCapture = (captureId: string, signal?: AbortSignal) => apiGet<OrderbookCapture>(`/api/orderbook/captures/${encode(captureId)}`, { signal })
