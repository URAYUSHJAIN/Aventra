import type { ReactNode } from 'react'
import { DayLabel } from '../adaptive/common'
import { Panel } from '../common/Panel'

// Alert days below the fixed limit have an alert, but no stored correlation, risk breakdown or evidence chain.
export function NotComputedPanel({ id, className, eyebrow, title, date, children }: { id?: string; className: string; eyebrow: string; title: string; date: string; children?: ReactNode }) {
  return <Panel id={id} className={className} eyebrow={eyebrow} titleId={`${className}-none`} title={<>{title} · <DayLabel date={date} /></>}>
    <p className="empty-note" role="status">Not computed for this day. Aventra stores this for the latest day and for days at or above the fixed limit.</p>
    {children}
  </Panel>
}
