import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { ErrorBoundary } from './ErrorBoundary'

let broken = true
function Panel({ name = 'Risk panel' }: { name?: string }) { if (broken) throw new Error('missing field'); return <p>{name}</p> }

beforeEach(() => { broken = true; vi.spyOn(console, 'error').mockImplementation(() => {}) })      // React logs every caught error
afterEach(cleanup)

describe('ErrorBoundary', () => {
  it('shows an error state for the broken part, keeps the rest and recovers on retry', () => {
    render(<><p>Other panel</p><ErrorBoundary><Panel /></ErrorBoundary></>)
    expect(screen.getByRole('alert').textContent).toContain('This part of the page could not be shown.')
    expect(screen.getByText('Other panel')).toBeTruthy()
    broken = false
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(screen.getByText('Risk panel')).toBeTruthy()
  })

  it('starts again when the reset key changes', () => {
    const view = render(<ErrorBoundary resetKey="A"><Panel /></ErrorBoundary>)
    broken = false
    view.rerender(<ErrorBoundary resetKey="A"><Panel /></ErrorBoundary>)
    expect(screen.getByRole('alert')).toBeTruthy()
    view.rerender(<ErrorBoundary resetKey="B"><Panel /></ErrorBoundary>)
    expect(screen.queryByRole('alert')).toBeNull()
    expect(screen.getByText('Risk panel')).toBeTruthy()
  })

  it('starts again on browser navigation', () => {
    render(<ErrorBoundary><Panel /></ErrorBoundary>)
    broken = false
    fireEvent.popState(window)
    expect(screen.getByText('Risk panel')).toBeTruthy()
  })
})
