import { useCallback, useEffect, useState } from 'react'
import { isWatchKey, readWatched, saveWatched } from '../utils/watch'

/** The assets starred in this browser. `stored` is false when the browser blocks storage. Another tab's change is followed. */
export function useWatched() {
  const [ids, setIds] = useState(readWatched)
  const [stored, setStored] = useState(true)
  useEffect(() => {
    const onStorage = (event: StorageEvent) => { if (isWatchKey(event.key)) setIds(readWatched()) }
    window.addEventListener('storage', onStorage)
    return () => window.removeEventListener('storage', onStorage)
  }, [])
  const toggle = useCallback((id: string) => {
    const next = ids.includes(id) ? ids.filter((x) => x !== id) : [...ids, id]
    setIds(next)
    setStored(saveWatched(next))
  }, [ids])
  return { ids, stored, toggle }
}
