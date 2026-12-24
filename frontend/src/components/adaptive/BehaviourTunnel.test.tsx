import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { adaptive } from '../../test/fixtures/adaptive'
import { fmtDate } from '../../utils/format'
import { BehaviourMap } from './BehaviourMap'
import { DayCursorProvider } from './DayCursor'
import type { TunnelScene } from './tunnelScene'

// jsdom has no WebGL, so the drawing itself is replaced here; it was checked in a browser. `broken` uses the real scene, which cannot start.
const fake = vi.hoisted(() => ({ broken: false, scene: null as unknown as Record<string, ReturnType<typeof vi.fn>> }))
vi.mock('./tunnelScene', async (original) => {
  const real = await original<typeof import('./tunnelScene')>()
  return { ...real, createTunnelScene: (...args: Parameters<typeof real.createTunnelScene>) => (fake.broken ? real.createTunnelScene(...args) : (fake.scene as unknown as TunnelScene)) }
})

const LATEST = '2026-12-23'
const show = (day = LATEST, block = adaptive) => <DayCursorProvider day={day}><BehaviourMap adaptive={block} date={day} latestDate={LATEST} /></DayCursorProvider>
const press = (name: string | RegExp) => fireEvent.click(screen.getByRole('button', { name }))
const reduceMotion = (matches: boolean) => vi.stubGlobal('matchMedia', () => ({ matches, addEventListener: () => {}, removeEventListener: () => {} }))
const lead = () => document.querySelector('.adaptive-lead')?.textContent
const open = async () => { press('Through time'); await waitFor(() => expect(document.querySelector('.tunnel-plot canvas')).toBeTruthy(), { timeout: 5000 }) }      // the canvas comes after the plot; the first import is slow

beforeEach(() => {
  fake.broken = false
  fake.scene = { resize: vi.fn(), setDays: vi.fn(), render: vi.fn(), nearest: vi.fn(() => 1), ends: vi.fn(() => ({ oldest: { x: 0, y: 0 }, newest: { x: 0, y: 0 } })), dispose: vi.fn() }
  vi.stubGlobal('WebGL2RenderingContext', class {})
  vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} })
  reduceMotion(true)
})
afterEach(() => { cleanup(); vi.useRealTimers(); vi.unstubAllGlobals() })

describe('behaviour map through time', () => {
  it('starts with the map and builds the tunnel only on request', async () => {
    render(show())
    expect(document.querySelector('.map-plot')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Map' }).getAttribute('aria-pressed')).toBe('true')
    await open()
    expect(document.querySelector('.map-plot')).toBeNull()
    expect(screen.getByRole('button', { name: 'Through time' }).getAttribute('aria-pressed')).toBe('true')
    expect(screen.getByText(/The one day that raised a signal lies outside the tube/)).toBeTruthy()
    press('Map')
    await waitFor(() => expect(document.querySelector('.map-plot')).toBeTruthy())
    expect(fake.scene.dispose).toHaveBeenCalledTimes(1)
  })

  it('has no switch where WebGL does not exist', () => {
    vi.stubGlobal('WebGL2RenderingContext', undefined)
    render(show())
    expect(screen.queryByRole('button', { name: 'Through time' })).toBeNull()
    expect(document.querySelector('.map-plot')).toBeTruthy()
  })

  it('returns to the map and says so when the 3D view cannot start', async () => {
    fake.broken = true
    vi.spyOn(console, 'error').mockImplementation(() => {})
    render(show())
    press('Through time')
    expect((await screen.findByText(/could not be shown on this device/, {}, { timeout: 5000 })).getAttribute('role')).toBe('status')
    expect(document.querySelector('.map-plot')).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Through time' })).toBeNull()
  })

  it('returns to the map when the WebGL context is lost', async () => {
    render(show())
    await open()
    fireEvent(document.querySelector('.tunnel-plot canvas')!, new Event('webglcontextlost', { cancelable: true }))
    expect(screen.getByText(/could not be shown on this device/)).toBeTruthy()
    expect(fake.scene.dispose).toHaveBeenCalled()
  })

  it('follows the slider: bright up to that day, which is also marked; a day without a position has no mark', async () => {
    render(show())
    await open()
    fireEvent.change(screen.getByRole('slider', { name: 'Replay day' }), { target: { value: '1' } })
    expect(fake.scene.setDays).toHaveBeenLastCalledWith(1, expect.objectContaining({ date: '2026-12-04', outside: true, signal: true }))
    fireEvent.change(screen.getByRole('slider', { name: 'Replay day' }), { target: { value: '2' } })
    expect(fake.scene.setDays).toHaveBeenLastCalledWith(2, null)
  })

  it('picks the nearest day with a click, not after a drag', async () => {
    render(show())
    await open()
    const plot = document.querySelector('.tunnel-plot')!
    fireEvent.pointerDown(plot, { button: 0, clientX: 10, clientY: 10 }); fireEvent.pointerMove(plot, { buttons: 1, clientX: 60, clientY: 10 }); fireEvent.pointerUp(plot, { clientX: 60, clientY: 10 })
    expect(lead()).toContain(fmtDate(LATEST))
    fireEvent.pointerDown(plot, { button: 0, clientX: 10, clientY: 10 }); fireEvent.pointerMove(plot, { buttons: 0, clientX: 60, clientY: 10 }); fireEvent.pointerUp(plot, { clientX: 60, clientY: 10 })      // released outside the plot
    expect(lead()).toContain(fmtDate(LATEST))
    fireEvent.pointerDown(plot, { button: 0, clientX: 10, clientY: 10 }); fireEvent.pointerUp(plot, { clientX: 10, clientY: 10 })
    expect(lead()).toContain(fmtDate('2026-12-04'))
  })

  it('states what the picture is', () => {
    render(show())
    expect(screen.getByText(/fitted once, on the days before this window/).textContent).toMatch(/not an alert by itself.*Each axis combines several behaviours/)
  })
})

describe('replay', () => {
  it('says how long the asset has been outside', () => {
    render(show('2026-12-04'))
    expect(lead()).toBe(`${fmtDate('2026-12-04')}: outside the normal region, for the first day.`)
  })

  it('moves every 280 ms, twice as fast on request, and rests 600 ms on a day with a signal', () => {
    vi.useFakeTimers()
    reduceMotion(false)
    render(show())
    const slider = screen.getByRole('slider', { name: 'Replay day' }) as HTMLInputElement
    const pass = (ms: number) => act(() => { vi.advanceTimersByTime(ms) })
    press('Play replay')
    pass(279); expect(slider.value).toBe('0')
    pass(1); expect(slider.value).toBe('1')
    pass(599); expect(slider.value).toBe('1')      // 4 December raised a signal
    pass(1); expect(slider.value).toBe('2')
    press('2× speed')
    pass(140); expect(slider.value).toBe('3')
    expect(screen.getByRole('button', { name: 'Play replay' })).toBeTruthy()
  })

  it('offers the way back to the selected day, by button and by Escape', () => {
    render(show())
    expect(screen.queryByRole('button', { name: /^Back to/ })).toBeNull()
    press('Previous day'); press('Previous day')
    expect(lead()).toContain(fmtDate('2026-12-04'))
    press(`Back to ${fmtDate(LATEST)}`)
    expect(lead()).toContain(fmtDate(LATEST))
    press('Previous day')
    fireEvent.keyDown(screen.getByRole('slider', { name: 'Replay day' }), { key: 'Escape' })
    expect(lead()).toContain(fmtDate(LATEST))
  })

  it('stops when the map leaves the screen, and when another day is chosen', () => {
    let leave = () => {}
    vi.stubGlobal('IntersectionObserver', class { constructor(callback: (entries: Array<{ isIntersecting: boolean }>) => void) { leave = () => callback([{ isIntersecting: false }]) } observe() {} disconnect() {} })
    const view = render(show())
    press('Play replay')
    act(() => leave())
    expect(screen.getByRole('button', { name: 'Play replay' })).toBeTruthy()
    press('Play replay')
    view.rerender(show('2026-12-04'))
    expect(screen.getByRole('button', { name: 'Play replay' })).toBeTruthy()
  })
})
