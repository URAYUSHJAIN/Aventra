import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, render, screen } from '@testing-library/react'
import App from './App'
import { mockFetch } from './test/fetchMock'

vi.mock('./pages/ResearchPage', () => ({ ResearchPage: () => { throw new Error('missing field') } }))

afterEach(() => { cleanup(); vi.unstubAllGlobals(); window.history.replaceState(null, '', '/') })

it('keeps the navigation and the footer when a page fails, and says so', async () => {
  vi.spyOn(console, 'error').mockImplementation(() => {})
  mockFetch(() => 'network-error')
  window.history.replaceState(null, '', '/research')
  render(<App />)
  expect((await screen.findByRole('alert')).textContent).toContain('This page could not be shown.')
  expect(screen.getByRole('navigation', { name: 'Main navigation' })).toBeTruthy()
  expect(screen.getByRole('contentinfo')).toBeTruthy()
})
