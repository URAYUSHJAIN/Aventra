import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { useReducedMotion } from '../hooks/useReducedMotion'
import { Footer } from '../components/common/Footer'

// The module remembers the choice, so every test starts with a fresh one through "system".
import { applyMotion, getMotionSetting, isMotionReduced, reducedMotionQuery, setMotionSetting } from './motion'

let system = false
let changes: Array<() => void> = []
beforeEach(() => {
  system = false; changes = []
  vi.stubGlobal('matchMedia', () => ({ get matches() { return system }, addEventListener: (_: string, f: () => void) => changes.push(f), removeEventListener: (_: string, f: () => void) => { changes = changes.filter((c) => c !== f) } }))
  vi.stubGlobal('fetch', vi.fn(() => new Promise(() => {})))
  setMotionSetting('system')
})
afterEach(() => { cleanup(); vi.unstubAllGlobals() })

function Probe() { return <output>{useReducedMotion() ? 'reduced' : 'full'}</output> }

describe('motion setting', () => {
  it('follows the system by default and writes the result to the html element', () => {
    applyMotion()
    expect(document.documentElement.dataset.motion).toBe('on')
    system = true
    applyMotion()
    expect(document.documentElement.dataset.motion).toBe('off')
  })

  it('lets "On" and "Off" win over the system and keeps the choice', () => {
    system = true
    setMotionSetting('on')
    expect([isMotionReduced(), document.documentElement.dataset.motion, localStorage.getItem('aventra-motion')]).toEqual([false, 'on', 'on'])
    system = false
    setMotionSetting('off')
    expect([isMotionReduced(), document.documentElement.dataset.motion, localStorage.getItem('aventra-motion')]).toEqual([true, 'off', 'off'])
    setMotionSetting('system')
    expect(localStorage.getItem('aventra-motion')).toBeNull()
  })

  it('works when storage is blocked', () => {
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new Error('blocked') })
    setMotionSetting('off')
    expect(getMotionSetting()).toBe('off')
    expect(isMotionReduced()).toBe(true)
  })

  it('updates components when the choice, the system or another tab changes', () => {
    render(<Probe />)
    expect(screen.getByText('full')).toBeTruthy()
    act(() => setMotionSetting('off'))
    expect(screen.getByText('reduced')).toBeTruthy()
    act(() => setMotionSetting('system'))
    act(() => { system = true; changes.forEach((f) => f()) })
    expect(screen.getByText('reduced')).toBeTruthy()
    act(() => { localStorage.setItem('aventra-motion', 'on'); window.dispatchEvent(new StorageEvent('storage', { key: 'aventra-motion' })) })
    expect(screen.getByText('full')).toBeTruthy()
    expect(document.documentElement.dataset.motion).toBe('on')
  })

  it('gives the 3D scenes a query that respects the choice', () => {
    system = true
    const query = reducedMotionQuery(), listener = vi.fn()
    query.addEventListener('change', listener)
    expect(query.matches).toBe(true)
    setMotionSetting('on')
    expect(query.matches).toBe(false)
    expect(listener).toHaveBeenCalledTimes(1)
    query.removeEventListener('change', listener)
    setMotionSetting('off')
    expect(listener).toHaveBeenCalledTimes(1)
  })

  it('has a control in the footer that says why motion is reduced', () => {
    system = true
    render(<Footer />)
    expect((screen.getByRole('radio', { name: 'System' }) as HTMLInputElement).checked).toBe(true)
    expect(screen.getByText('Your device asks for less motion.')).toBeTruthy()
    fireEvent.click(screen.getByRole('radio', { name: 'On' }))
    expect(document.documentElement.dataset.motion).toBe('on')
    expect(screen.queryByText('Your device asks for less motion.')).toBeNull()
  })
})
