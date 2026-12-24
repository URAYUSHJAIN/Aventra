import { createContext, useContext, useMemo, useState, type ReactNode } from 'react'

// One day highlighted across every chart of the workspace: the pointer first, then the replay position, then the selected day.
interface DayCursorValue {
  /** The selected day (day picker). */
  day: string
  /** The highlighted day. `cursor` is the same value under its older name. */
  date: string
  cursor: string
  /** The day pinned by a click, a key or the replay; null while the selected day is shown. */
  replay: string | null
  hovering: boolean
  setHover: (date: string | null) => void
  setReplay: (date: string | null) => void
  /** Back to the selected day. */
  reset: () => void
}
type Position = { day: string; date: string } | null

const DayCursorContext = createContext<DayCursorValue | null>(null)

/** A position belongs to the selected day it was made for, so it ends by itself when another day is chosen. Key the provider by run, not by day. */
export function DayCursorProvider({ day, children }: { day: string; children: ReactNode }) {
  const [hoverAt, setHoverAt] = useState<Position>(null)
  const [replayAt, setReplayAt] = useState<Position>(null)
  const hover = hoverAt && hoverAt.day === day ? hoverAt.date : null
  const replay = replayAt && replayAt.day === day ? replayAt.date : null
  const actions = useMemo(() => {
    const next = (date: string | null) => (previous: Position): Position => (date === null ? null : previous?.day === day && previous.date === date ? previous : { day, date })
    const setHover = (date: string | null) => setHoverAt(next(date)), setReplay = (date: string | null) => setReplayAt(next(date))
    return { setHover, setReplay, reset: () => { setHover(null); setReplay(null) } }
  }, [day])
  const value = useMemo(() => { const date = hover ?? replay ?? day; return { day, date, cursor: date, replay, hovering: hover !== null, ...actions } }, [hover, replay, day, actions])
  return <DayCursorContext.Provider value={value}>{children}</DayCursorContext.Provider>
}

/** Null outside a DayCursorProvider: the chart then keeps its own cursor. */
export const useOptionalDayCursor = () => useContext(DayCursorContext)

export function useDayCursor(): DayCursorValue {
  const value = useContext(DayCursorContext)
  if (!value) throw new Error('useDayCursor needs a DayCursorProvider')
  return value
}
