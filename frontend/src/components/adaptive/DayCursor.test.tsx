import { useState } from 'react'
import { afterEach, describe, expect, it } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { adaptive } from '../../test/fixtures/adaptive'
import { fmtDate } from '../../utils/format'
import { Panel } from '../common/Panel'
import { AdaptiveLimitPanel } from './AdaptiveLimitPanel'
import { DayLabel, NotValidatedBadge } from './common'
import { DayCursorProvider, useDayCursor } from './DayCursor'

const LATEST = adaptive.current.date
afterEach(cleanup)

function Probe() {
  const { day, date, replay, setHover, setReplay } = useDayCursor()
  const [kept, setKept] = useState(0)
  return <><output>{`${day}|${date}|${replay}|${kept}`}</output><button onClick={() => { setReplay('2026-12-02'); setKept(1) }}>pin</button><button onClick={() => setHover('2026-12-03')}>hover</button></>
}

describe('day cursor', () => {
  it('drops an old position when another day is chosen, without rebuilding the panels', () => {
    const view = (day: string) => <DayCursorProvider day={day}><Probe /></DayCursorProvider>
    const { rerender } = render(view('2026-12-05'))
    fireEvent.click(screen.getByText('pin'))
    expect(screen.getByText('2026-12-05|2026-12-02|2026-12-02|1')).toBeTruthy()
    fireEvent.click(screen.getByText('hover'))
    expect(screen.getByText('2026-12-05|2026-12-03|2026-12-02|1')).toBeTruthy()
    rerender(view('2026-12-04'))
    expect(screen.getByText('2026-12-04|2026-12-04|null|1')).toBeTruthy()
  })

  it('offers the way back from a pinned day in the limit panel', () => {
    render(<DayCursorProvider day={LATEST}><AdaptiveLimitPanel adaptive={adaptive} date={LATEST} latestDate={LATEST} /></DayCursorProvider>)
    const back = screen.getByText(`Back to ${fmtDate(LATEST)}`).closest('button') as HTMLButtonElement
    const chart = screen.getByRole('slider', { name: 'Day in the score chart' })
    expect(back.className).toContain('is-idle')
    fireEvent.keyDown(chart, { key: 'ArrowLeft' })
    expect(back.className).not.toContain('is-idle')
    fireEvent.click(back)
    expect(back.className).toContain('is-idle')
    expect(document.activeElement).toBe(chart)
    fireEvent.keyDown(chart, { key: 'ArrowLeft' }); fireEvent.keyDown(chart, { key: 'Escape' })
    expect(chart.getAttribute('aria-valuetext')).toContain(fmtDate(LATEST))
  })
})

describe('repeated notices', () => {
  it('keeps the full notice outside panels and the same words behind a mark inside them', () => {
    render(<><NotValidatedBadge /><Panel eyebrow="E" title="T" titleId="t" aside={<NotValidatedBadge />}>body</Panel></>)
    expect(document.querySelector('.not-validated')?.textContent).toBe('Additional signal · not validatedIt does not change the anomaly score, the 0.65 threshold or the risk score.')
    const mark = screen.getByRole('button', { name: 'Additional signal · not validated' })
    expect(document.getElementById(mark.getAttribute('aria-describedby')!)?.textContent).toContain('It does not change the anomaly score')
    fireEvent.focus(mark)
    expect(mark.parentElement?.className).toContain('is-open')
    fireEvent.keyDown(mark, { key: 'Escape' })
    expect(mark.parentElement?.className).not.toContain('is-open')
  })

  it('tints a date only after it changed', () => {
    const { rerender } = render(<DayLabel date="2026-12-01" />)
    expect(document.querySelector('.is-changed')).toBeNull()
    rerender(<DayLabel date="2026-12-02" />)
    expect(document.querySelector('.is-changed')?.textContent).toBe(fmtDate('2026-12-02'))
  })
})
