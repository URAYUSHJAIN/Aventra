// Watched assets and the time of the previous visit to /today. Kept only in this browser (localStorage); nothing is sent to the server.
// When storage is blocked, the choice lasts until the page is closed and there is no previous visit to compare with.
const WATCH_KEY = 'aventra-watched', VISIT_KEY = 'aventra-today-visit'
const MAX_WATCHED = 200
/** Reloading the page within this time continues the same visit, so its new alerts do not disappear. */
export const SAME_VISIT_MS = 30 * 60_000

export interface Visit { previous: string | null; latest: string }

function read(key: string): unknown { try { return JSON.parse(window.localStorage.getItem(key) ?? 'null') } catch { return null } }
/** False when the browser refused to store the value. */
function write(key: string, value: unknown) { try { window.localStorage.setItem(key, JSON.stringify(value)); return true } catch { return false } }
const isTime = (value: unknown): value is string => typeof value === 'string' && !Number.isNaN(Date.parse(value))

export function readWatched(): string[] {
  const stored = read(WATCH_KEY)
  return Array.isArray(stored) ? [...new Set(stored.filter((id): id is string => typeof id === 'string'))].slice(0, MAX_WATCHED) : []
}
export const saveWatched = (ids: string[]) => write(WATCH_KEY, ids.slice(0, MAX_WATCHED))
export const isWatchKey = (key: string | null) => key === WATCH_KEY || key === null

/** Records this visit and returns the start of the one before it (null on the first visit). */
export function startVisit(now = new Date()): string | null {
  const raw = read(VISIT_KEY) as Partial<Visit> | null
  const stored = raw && isTime(raw.latest) ? { latest: raw.latest, previous: isTime(raw.previous) ? raw.previous : null } : null
  const same = stored !== null && now.getTime() - Date.parse(stored.latest) < SAME_VISIT_MS
  const visit: Visit = same ? stored : { previous: stored?.latest ?? null, latest: now.toISOString() }
  write(VISIT_KEY, visit)
  return visit.previous
}
