import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { useScrollSpy } from './useScrollSpy'

const IDS = ['one', 'two', 'three']
const tops: Record<string, number> = { one: 0, two: 1000, three: 2000 }
let y = 0
function Page() {
  const active = useScrollSpy(IDS)
  return <><nav>{IDS.map((id) => <a key={id} href={`#${id}`} aria-current={active === id ? 'true' : undefined}>{id}</a>)}</nav>{IDS.map((id) => <section key={id} id={id} />)}</>
}
const active = () => document.querySelector('[aria-current]')?.textContent
const scrollTo = (value: number) => { y = value; act(() => { fireEvent.scroll(window) }) }

beforeEach(() => {
  y = 0
  vi.stubGlobal('requestAnimationFrame', (run: FrameRequestCallback) => { run(0); return 0 })
  Object.defineProperty(window, 'scrollY', { configurable: true, get: () => y })
  Object.defineProperty(document.documentElement, 'scrollHeight', { configurable: true, value: 4000 })
  vi.spyOn(Element.prototype, 'getBoundingClientRect').mockImplementation(function (this: Element) { return { top: (tops[this.id] ?? 0) - y } as DOMRect })
})
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); Reflect.deleteProperty(document.documentElement, 'scrollHeight'); Reflect.deleteProperty(window, 'scrollY'); window.history.replaceState(null, '', '/') })

describe('useScrollSpy', () => {
  it('follows the position on the page, and the end of the page belongs to the last section', () => {
    render(<Page />)
    expect(active()).toBe('one')
    scrollTo(1100)
    expect(active()).toBe('two')
    scrollTo(4000 - window.innerHeight)
    expect(active()).toBe('three')
  })

  it('marks a clicked link at once and keeps it while the page moves, until the reader scrolls', () => {
    render(<Page />)
    fireEvent.click(screen.getByText('three'))
    expect(active()).toBe('three')
    scrollTo(1100)      // the scroll movement started by the click passes another section
    expect(active()).toBe('three')
    fireEvent.wheel(window)
    scrollTo(1200)
    expect(active()).toBe('two')
  })
})
