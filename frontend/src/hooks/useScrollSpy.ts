import { useCallback, useEffect, useRef, useState } from 'react'

const SCROLL_KEYS = new Set(['ArrowUp', 'ArrowDown', 'PageUp', 'PageDown', 'Home', 'End', ' '])
const px = (value: string) => parseFloat(value) || 0

/** The last section whose top has reached the line where an anchor link stops: the page's scroll padding plus the section's own scroll margin. */
export function sectionInView(ids: readonly string[]) {
  const padding = px(getComputedStyle(document.documentElement).scrollPaddingTop)
  const sections = ids.map((id) => document.getElementById(id)).filter((el): el is HTMLElement => el !== null)
  if (window.scrollY <= 0 || sections.length === 0) return ids[0]
  // The last sections of a page cannot reach the line, so the end of the page belongs to the last one.
  if (Math.ceil(window.scrollY + window.innerHeight) >= document.documentElement.scrollHeight) return sections[sections.length - 1].id
  const reached = sections.filter((el) => el.getBoundingClientRect().top <= padding + px(getComputedStyle(el).scrollMarginTop) + 4)
  return reached[reached.length - 1]?.id ?? ids[0]
}

/**
 * The section to highlight in a list of in-page links, and a function to choose one (for controls that are not links).
 * A chosen section is set at once and stays until the reader scrolls: the end of the scroll movement never overrules the click.
 */
export function useSectionSpy(ids: readonly string[], enabled = true) {
  const [active, setActive] = useState(ids[0] ?? '')
  const held = useRef(false)
  const key = ids.join('|')
  const choose = useCallback((id: string) => { held.current = true; setActive(id) }, [])
  useEffect(() => {
    if (!enabled) return
    const known = key.split('|')
    const fromHash = () => { const id = decodeURIComponent(window.location.hash.slice(1)); if (known.includes(id)) choose(id) }
    const onClick = (event: MouseEvent) => { const id = (event.target as Element | null)?.closest?.('a[href^="#"]')?.getAttribute('href')?.slice(1); if (id && known.includes(id)) choose(id) }
    const release = () => { held.current = false }
    const onKey = (event: KeyboardEvent) => { if (SCROLL_KEYS.has(event.key)) release() }
    const onPointer = (event: PointerEvent) => { if (event.target === document.documentElement) release() }      // the scroll bar
    let frame = 0
    const onScroll = () => { if (!held.current && !frame) frame = requestAnimationFrame(() => { frame = 0; if (!held.current) setActive(sectionInView(known)) }) }
    fromHash()
    window.addEventListener('hashchange', fromHash)
    document.addEventListener('click', onClick)
    window.addEventListener('scroll', onScroll, { passive: true })
    window.addEventListener('wheel', release, { passive: true })
    window.addEventListener('touchmove', release, { passive: true })
    window.addEventListener('keydown', onKey)
    window.addEventListener('pointerdown', onPointer)
    return () => {
      cancelAnimationFrame(frame)
      window.removeEventListener('hashchange', fromHash)
      document.removeEventListener('click', onClick)
      window.removeEventListener('scroll', onScroll)
      window.removeEventListener('wheel', release)
      window.removeEventListener('touchmove', release)
      window.removeEventListener('keydown', onKey)
      window.removeEventListener('pointerdown', onPointer)
    }
  }, [key, enabled, choose])
  return [active, choose] as const
}

// Highlights the section currently in view (used by in-page section links).
export function useScrollSpy(ids: readonly string[], enabled = true) { return useSectionSpy(ids, enabled)[0] }
