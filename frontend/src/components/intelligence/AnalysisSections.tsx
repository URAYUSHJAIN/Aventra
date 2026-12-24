import { createContext, useCallback, useContext, useEffect, useState, type MouseEvent, type ReactNode } from 'react'
import { flushSync } from 'react-dom'
import { ErrorBoundary } from '../common/ErrorBoundary'

// The folded sections under "Full analysis". Which ones are open is kept above them, so links, tabs and printing can open a section.
interface Sections { isOpen: (id: string) => boolean; set: (id: string, open: boolean) => void }
const SectionsContext = createContext<Sections>({ isOpen: () => true, set: () => {} })
export const SectionsProvider = SectionsContext.Provider

const targetId = () => { try { return decodeURIComponent(window.location.hash.slice(1)) } catch { return '' } }

/** `ready` turns true when the sections exist: a link such as #risk is then followed, also when it was in the address from the start. */
export function useSections(ready: string | undefined) {
  const [open, setOpen] = useState<ReadonlySet<string>>(() => new Set())
  const [printing, setPrinting] = useState(false)
  const set = useCallback((id: string, value: boolean) => setOpen((before) => { if (before.has(id) === value) return before; const next = new Set(before); if (value) next.add(id); else next.delete(id); return next }), [])
  /** Opens the section that is or contains the element, then moves there. */
  const reveal = useCallback((id: string) => {
    const element = id ? document.getElementById(id) : null
    if (!element) return
    const section = element.closest('details.fold')?.id
    if (section) flushSync(() => set(section, true))
    element.scrollIntoView?.()
  }, [set])
  useEffect(() => {
    if (!ready) return
    // After this commit: flushSync is not allowed inside an effect.
    const timer = setTimeout(() => reveal(targetId()))
    const onHash = () => reveal(targetId())
    window.addEventListener('hashchange', onHash)
    return () => { clearTimeout(timer); window.removeEventListener('hashchange', onHash) }
  }, [ready, reveal])
  useEffect(() => {
    const before = () => flushSync(() => setPrinting(true)), after = () => setPrinting(false)
    window.addEventListener('beforeprint', before)
    window.addEventListener('afterprint', after)
    return () => { window.removeEventListener('beforeprint', before); window.removeEventListener('afterprint', after) }
  }, [])
  const isOpen = useCallback((id: string) => printing || open.has(id), [printing, open])
  return { isOpen, set, reveal }
}

function Line({ of }: { of: () => ReactNode }) { return <>{of()}</> }

/** One section: its name and a one-line summary are always visible, the panel is inside. A broken panel or summary stays inside the section. */
export function Fold({ id, title, line, resetKey, children }: { id: string; title: string; line: () => ReactNode; resetKey?: unknown; children: ReactNode }) {
  const { isOpen, set } = useContext(SectionsContext)
  const toggle = (event: MouseEvent<HTMLElement>) => {
    event.preventDefault()
    // The browser can open a section by itself (find in page), so the element is asked, not the state.
    const details = event.currentTarget.parentElement as HTMLDetailsElement, next = !details.open
    set(id, next)
    details.open = next
  }
  return <details className="fold" id={id} open={isOpen(id)}>
    <summary onClick={toggle}><h2>{title}</h2><span className="fold-line"><ErrorBoundary resetKey={resetKey} fallback={() => 'Open this section for the details.'}><Line of={line} /></ErrorBoundary></span></summary>
    <div className="fold-body"><ErrorBoundary resetKey={resetKey} message={`“${title}” could not be shown. The other sections are not affected.`}>{children}</ErrorBoundary></div>
  </details>
}
