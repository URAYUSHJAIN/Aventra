import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { DayCursorProvider } from '../adaptive/DayCursor'
import { fmtDate } from '../../utils/format'
import { LineChart, type ChartPoint } from './LineChart'

const DAYS = ['2026-12-01', '2026-12-02', '2026-12-03', '2026-12-04', '2026-12-05']
const points: ChartPoint[] = DAYS.map((label, i) => ({ label, value: i === 2 ? null : 10 + i, highlight: i === 1 }))
const slider = (name = 'Price') => screen.getByRole('slider', { name })
const readout = (index = 0) => document.querySelectorAll('.chart-readout')[index].textContent
// jsdom has no layout: the plot is 800 px wide, as many units as the drawing.
const layout = () => vi.spyOn(Element.prototype, 'getBoundingClientRect').mockReturnValue({ left: 0, top: 0, width: 800, height: 220, right: 800, bottom: 220, x: 0, y: 0, toJSON: () => ({}) })
afterEach(cleanup)

describe('LineChart crosshair', () => {
  it('shows the latest value and formatted dates before anything is pointed at', () => {
    render(<LineChart points={points} ariaLabel="Price" />)
    expect(readout()).toBe(`${fmtDate('2026-12-05')} 14.00`)
    expect(document.querySelector('.chart-cursor')).toBeNull()
    expect(document.querySelector('.chart-caption')?.textContent).toContain(fmtDate('2026-12-01'))
    expect(document.querySelector('.chart-caption')?.textContent).not.toContain('2026-12-01')
  })

  it('moves by keyboard, names a missing value and leaves with Escape', () => {
    render(<LineChart points={points} ariaLabel="Price" />)
    fireEvent.keyDown(slider(), { key: 'Home' })
    expect(slider().getAttribute('aria-valuetext')).toBe(`${fmtDate('2026-12-01')}. 10.00`)
    fireEvent.keyDown(slider(), { key: 'ArrowRight' }); fireEvent.keyDown(slider(), { key: 'ArrowRight' })
    expect(readout()).toContain('no value')
    expect(document.querySelector('.chart-cursor-dot')).toBeNull()
    fireEvent.keyDown(slider(), { key: 'Escape' })
    expect(document.querySelector('.chart-cursor')).toBeNull()
  })

  it('selects a flagged day by click and by Enter, and only pins another day', () => {
    layout()
    const onSelect = vi.fn()
    render(<LineChart points={points} ariaLabel="Price" onSelect={onSelect} />)
    fireEvent.click(slider(), { clientX: 10, clientY: 210 })
    expect(onSelect).not.toHaveBeenCalled()
    expect(readout()).toContain(fmtDate('2026-12-01'))
    fireEvent.click(slider(), { clientX: 205, clientY: 160 })      // the marker of 2 December is at 205, 160
    expect(onSelect).toHaveBeenLastCalledWith('2026-12-02')
    fireEvent.keyDown(slider(), { key: 'ArrowRight' })
    expect(readout()).toContain('flagged')
    fireEvent.keyDown(slider(), { key: 'Enter' })
    expect(onSelect).toHaveBeenCalledTimes(2)
  })

  it('shares one day with the other charts of the workspace and says when it has no such day', () => {
    render(<DayCursorProvider day="2026-12-05"><LineChart points={points} ariaLabel="Price" /><LineChart points={points.slice(1)} ariaLabel="Volume" /></DayCursorProvider>)
    fireEvent.keyDown(slider(), { key: 'ArrowLeft' })
    expect(readout(0)).toContain(fmtDate('2026-12-04'))
    expect(readout(1)).toContain(fmtDate('2026-12-04'))
    fireEvent.keyDown(slider(), { key: 'Home' })
    expect(readout(1)).toBe(`${fmtDate('2026-12-01')} is outside this chart`)
  })

  it('draws a gap for a missing day', () => {
    render(<LineChart points={points} ariaLabel="Price" />)
    expect([...document.querySelectorAll('.chart-series')].map((l) => l.getAttribute('points')!.split(' ').length)).toEqual([2, 2])
  })

  it('names the band as the caller asks', () => {
    render(<LineChart points={DAYS.map((label) => ({ label, value: 0.1, lower: 0, upper: 0.5 }))} ariaLabel="Score" rangeText={(_, upper) => `adaptive limit ${upper}`} />)
    expect(readout()).toContain('adaptive limit 0.50'); expect(readout()).not.toContain('usual range')
  })

  it('gives the usual range where the chart has a band', () => {
    render(<LineChart points={points.map((p) => ({ ...p, value: p.value ?? 12, lower: 5, upper: 20 }))} ariaLabel="Volume" bandLabel="baseline" />)
    expect(readout()).toContain('usual range 5.00 – 20.00')
  })
})
