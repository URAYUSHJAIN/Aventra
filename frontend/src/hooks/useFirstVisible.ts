import { useEffect, useRef, useState } from 'react'

/** Turns true once, when the element first scrolls into view. True from the start where IntersectionObserver is missing, so nothing stays hidden. */
export function useFirstVisible<T extends Element>() {
  const ref = useRef<T>(null)
  const [seen, setSeen] = useState(() => typeof IntersectionObserver === 'undefined')
  useEffect(() => {
    if (seen || !ref.current) return
    const observer = new IntersectionObserver((entries) => { if (entries.some((e) => e.isIntersecting)) { setSeen(true); observer.disconnect() } }, { threshold: 0.15 })
    observer.observe(ref.current)
    return () => observer.disconnect()
  }, [seen])
  return [ref, seen] as const
}
