import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, render, waitFor } from '@testing-library/react'

const create = vi.hoisted(() => vi.fn())
vi.mock('./scenes/terrain', () => ({ default: create }))

type Callback = (entries: Array<{ isIntersecting: boolean }>) => void
let observers: Array<{ callback: Callback; margin?: string; connected: boolean }> = []

beforeEach(() => {
  vi.resetModules()
  observers = []
  create.mockReset().mockReturnValue({ render: vi.fn(), resize: vi.fn(), dispose: vi.fn(), staticTime: 0 })
  vi.stubGlobal('IntersectionObserver', class { entry; constructor(callback: Callback, options?: { rootMargin?: string }) { this.entry = { callback, margin: options?.rootMargin, connected: true }; observers.push(this.entry) } observe() {} unobserve() {} disconnect() { this.entry.connected = false } })
  vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} })
  vi.stubGlobal('matchMedia', () => ({ matches: true, addEventListener() {}, removeEventListener() {} }))
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue({ getExtension: () => null } as unknown as RenderingContext as never)
})
afterEach(() => { cleanup(); vi.unstubAllGlobals() })

describe('Scene3D', () => {
  it('loads the 3D scene only when the container comes near the viewport', async () => {
    const { Scene3D } = await import('./Scene3D')
    const view = render(<Scene3D scene="terrain" />)
    const near = observers.find((o) => o.margin === '300px')!
    await act(async () => { near.callback([{ isIntersecting: false }]); await new Promise((r) => setTimeout(r, 20)) })
    expect(create).not.toHaveBeenCalled()
    expect(view.container.querySelector('svg.scene-fallback')).toBeTruthy()      // the still image holds the place
    act(() => near.callback([{ isIntersecting: true }]))
    await waitFor(() => expect(view.container.querySelector('.is-webgl')).toBeTruthy())
    expect(create).toHaveBeenCalledTimes(1)
    expect(near.connected).toBe(false)
  })
})
