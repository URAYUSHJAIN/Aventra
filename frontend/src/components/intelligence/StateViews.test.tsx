import { afterEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { ApiError } from '../../services/apiClient'
import type { ProviderAttempt } from '../../types/api'
import { DataUnavailableState, ErrorState, LoadingState } from './StateViews'

const noKey: ProviderAttempt = { provider: 'upstox', status: 'PROVIDER_UNAVAILABLE', reason: 'missing_credentials', detail: 'set UPSTOX_ACCESS_TOKEN to enable upstox' }
const offline: ProviderAttempt = { provider: 'alpha_vantage', status: 'PROVIDER_UNAVAILABLE', reason: 'network', detail: 'timeout' }
const unavailable = (attempts: ProviderAttempt[]) => new ApiError('no legitimate provider returned data for this instrument.', 'unavailable', 503, 'PROVIDER_UNAVAILABLE', attempts)

afterEach(() => { cleanup(); vi.useRealTimers() })

describe('DataUnavailableState', () => {
  it('explains a missing key in plain words, offers working instruments and no useless retry', () => {
    render(<DataUnavailableState error={unavailable([noKey])} message="raw" subject="Reliance" onRetry={() => {}} />)
    const alert = screen.getByRole('alert')
    expect(alert.textContent).toContain('We can’t show Reliance yet')
    expect(alert.textContent).toContain('Its data needs a key (Upstox) that this server does not have. Nothing is estimated or made up.')
    expect(screen.queryByRole('button', { name: /Try again/ })).toBeNull()
    expect(screen.getAllByRole('link').map((a) => a.getAttribute('href')).slice(0, 3)).toEqual(['/intelligence?id=CRYPTO%3ABTC-USDT', '/intelligence?id=FX%3AUSDINR', '/intelligence?id=MF-IN%3A122639'])
    const details = screen.getByText('Technical details').closest('details')!
    expect(details.open).toBe(false)
    expect(details.textContent).toContain('set UPSTOX_ACCESS_TOKEN to enable upstox')
  })

  it('still offers a retry when at least one attempt failed for another reason', () => {
    const onRetry = vi.fn()
    render(<DataUnavailableState error={unavailable([noKey, offline])} message="raw" onRetry={onRetry} />)
    expect(screen.getByRole('alert').textContent).toContain('Data unavailable / insufficient source data')
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(onRetry).toHaveBeenCalledTimes(1)
  })
})

describe('ErrorState and LoadingState', () => {
  it('keeps the message while a retry is running and ignores further clicks', () => {
    const onRetry = vi.fn()
    render(<ErrorState message="Offline." onRetry={onRetry} retrying />)
    fireEvent.click(screen.getByRole('button', { name: 'Trying again…' }))
    expect(onRetry).not.toHaveBeenCalled()
    expect(screen.getByRole('alert').textContent).toContain('Offline.')
  })

  it('explains a long wait only after five seconds', () => {
    vi.useFakeTimers()
    render(<LoadingState />)
    expect(screen.queryByText(/up to a minute/)).toBeNull()
    act(() => { vi.advanceTimersByTime(5_000) })
    expect(screen.getByText(/up to a minute/)).toBeTruthy()
  })
})
