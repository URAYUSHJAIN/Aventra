import { useEffect, type RefObject } from 'react'

const fields = new Set<HTMLInputElement>()
const shown = (field: HTMLInputElement) => { const box = field.getBoundingClientRect(); return !field.closest('[hidden]') && (field.checkVisibility?.() ?? true) && box.bottom >= 0 && box.top <= window.innerHeight }

// One listener for all search fields: "/" goes to the last visible one in the page, so the page's own search wins over the navigation bar.
function onSlash(event: KeyboardEvent) {
  if (event.key !== '/' || event.ctrlKey || event.metaKey || event.altKey || event.defaultPrevented) return
  if (event.target instanceof HTMLElement && (event.target.isContentEditable || event.target.closest('input, textarea, select'))) return
  const field = [...fields].filter(shown).sort((a, b) => (a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1)).pop()
  if (!field) return
  event.preventDefault()
  field.focus()
}

export function useSlashFocus(ref: RefObject<HTMLInputElement | null>) {
  useEffect(() => {
    const field = ref.current
    if (!field) return
    if (fields.size === 0) document.addEventListener('keydown', onSlash)
    fields.add(field)
    return () => { fields.delete(field); if (fields.size === 0) document.removeEventListener('keydown', onSlash) }
  }, [ref])
}
