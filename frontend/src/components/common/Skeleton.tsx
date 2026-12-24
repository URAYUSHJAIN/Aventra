import { useEffect, useState, type ReactNode } from 'react'

/** Turns true after `ms`, so a fast answer never flashes a placeholder. */
export function useDelayed(ms = 200) {
  const [ready, setReady] = useState(ms <= 0)
  useEffect(() => { const timer = setTimeout(() => setReady(true), ms); return () => clearTimeout(timer) }, [ms])
  return ready
}

/** One placeholder block. Sizes are CSS lengths; it does not move or shimmer. */
export function SkeletonBlock({ width = '100%', height = '1em', className = '' }: { width?: string; height?: string; className?: string }) {
  return <i className={`sk-block ${className}`.trim()} style={{ width, height }} />
}

/**
 * Loading state in the shape of the result. `label` is announced and shown at once to screen readers; the blocks (children) appear after `delay` ms.
 * Give the children the real layout classes, so nothing jumps when the data arrives.
 */
export function Skeleton({ label, hint, delay = 200, children, className = '' }: { label: ReactNode; hint?: ReactNode; delay?: number; children?: ReactNode; className?: string }) {
  const visible = useDelayed(delay)
  return <div className={`skeleton${visible ? ' is-visible' : ''} ${className}`.trim()}>
    <p className={visible ? 'sk-label' : 'sr-only'} role="status">{label}{hint && <small>{hint}</small>}</p>
    {visible && <div aria-hidden="true">{children}</div>}
  </div>
}

/** The analysis page while its result is loading: name, price, verdict, tabs and the first chart. */
export function AnalysisSkeleton({ name, label, hint }: { name?: string | null; label: ReactNode; hint?: ReactNode }) {
  return <Skeleton label={label} hint={hint} className="sk-analysis">
    <div className="ws-identity"><div className="ws-id">{name ? <p className="sk-name">{name}</p> : <SkeletonBlock width="260px" height="44px" />}</div><div className="ws-quote"><SkeletonBlock width="150px" height="12px" /><SkeletonBlock width="210px" height="34px" /></div></div>
    <div className="verdict tone-neutral"><SkeletonBlock width="26px" height="26px" className="verdict-icon" /><div className="verdict-text"><SkeletonBlock width="190px" height="12px" /><SkeletonBlock width="min(620px, 94%)" height="34px" /><SkeletonBlock width="min(520px, 80%)" height="16px" /></div></div>
    <div className="panel"><SkeletonBlock width="300px" height="26px" /><SkeletonBlock height="260px" /></div>
  </Skeleton>
}
