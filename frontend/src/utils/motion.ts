// The one place that decides how much the interface moves. The visitor's choice (footer, stored in localStorage) wins over the system setting.
// `html[data-motion]` always holds the result, "on" or "off", also for "system". So stylesheets use `html[data-motion='off']` and never
// `@media (prefers-reduced-motion)`, which would ignore the choice "On". Components use useReducedMotion(); other code reducedMotionQuery().
export type MotionSetting = 'system' | 'on' | 'off'
const KEY = 'aventra-motion'
/** Same as --t-base in tokens.css, for the few animations that start from code. */
export const MOTION_BASE_MS = 300
export const MOTION_EASE = 'cubic-bezier(.2, .7, .2, 1)'

const systemQuery = () => (typeof window !== 'undefined' && typeof window.matchMedia === 'function' ? window.matchMedia('(prefers-reduced-motion: reduce)') : null)
const parse = (value: string | null): MotionSetting => (value === 'on' || value === 'off' ? value : 'system')
function stored(): MotionSetting { try { return parse(window.localStorage.getItem(KEY)) } catch { return 'system' } }

let chosen: MotionSetting | null = null      // also keeps the choice for this page when storage is blocked
const listeners = new Set<() => void>()
const notify = () => listeners.forEach((listener) => listener())

export const getMotionSetting = (): MotionSetting => (chosen ??= stored())
export const systemReducesMotion = () => systemQuery()?.matches ?? false
export const isMotionReduced = () => { const setting = getMotionSetting(); return setting === 'off' || (setting === 'system' && systemReducesMotion()) }

export function setMotionSetting(setting: MotionSetting) {
  chosen = setting
  try { if (setting === 'system') window.localStorage.removeItem(KEY); else window.localStorage.setItem(KEY, setting) } catch { /* storage is blocked: the choice lasts until the page is closed */ }
  applyMotion()
  notify()
}

/** Writes the result to `html[data-motion]`. main.tsx calls it before the first render. */
export function applyMotion() { document.documentElement.dataset.motion = isMotionReduced() ? 'off' : 'on' }

/** Calls back when the choice (here or in another tab) or the system setting changes. */
export function subscribeMotion(listener: () => void) {
  const media = systemQuery()
  const onSystem = () => { applyMotion(); listener() }
  const onStorage = (event: StorageEvent) => { if (event.key !== KEY && event.key !== null) return; chosen = stored(); applyMotion(); listener() }
  listeners.add(listener)
  media?.addEventListener?.('change', onSystem)
  window.addEventListener('storage', onStorage)
  return () => { listeners.delete(listener); media?.removeEventListener?.('change', onSystem); window.removeEventListener('storage', onStorage) }
}

/** Drop-in for `matchMedia('(prefers-reduced-motion: reduce)')` that respects the visitor's choice (used by the 3D scenes). */
export function reducedMotionQuery() {
  const stops = new Map<() => void, () => void>()
  return {
    get matches() { return isMotionReduced() },
    addEventListener(_type: 'change', listener: () => void) { if (!stops.has(listener)) stops.set(listener, subscribeMotion(listener)) },
    removeEventListener(_type: 'change', listener: () => void) { stops.get(listener)?.(); stops.delete(listener) },
  }
}
