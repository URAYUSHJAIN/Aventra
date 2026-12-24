// Pure helpers for the family view: grouping by country, the short first view and the positions of the map.
import type { CompanyChild } from '../../types/api'
import { countryName, displayName } from './companyText'

export const FIRST_VIEW = 24      // subsidiaries shown before "Show all"
export interface ChildGroup { country: string; label: string; total: number; items: CompanyChild[] }

/** Groups by country, largest first. Without `all`, the places are dealt out in turns, so that small countries stay visible. */
export function groupChildren(children: CompanyChild[], filter: string, all: boolean): ChildGroup[] {
  const words = filter.toLocaleLowerCase().split(/\s+/).filter(Boolean)
  const byCountry = new Map<string, CompanyChild[]>()
  for (const child of children) {
    const text = `${child.legal_name} ${displayName(child)}`.toLocaleLowerCase()
    if (words.every((word) => text.includes(word))) byCountry.set(child.country ?? '', [...(byCountry.get(child.country ?? '') ?? []), child])
  }
  const groups = [...byCountry].map(([country, items]) => ({ country, label: countryName(country || null), total: items.length, items })).sort((a, b) => b.total - a.total || a.label.localeCompare(b.label))
  if (all || groups.reduce((sum, g) => sum + g.total, 0) <= FIRST_VIEW) return groups
  const take = groups.map(() => 0)
  for (let left = FIRST_VIEW; left > 0;) {
    const before = left
    groups.forEach((g, i) => { if (left > 0 && take[i] < g.total) { take[i]++; left-- } })
    if (left === before) break
  }
  return groups.map((g, i) => ({ ...g, items: g.items.slice(0, take[i]) }))
}

export const WIDTH = 760
export const CENTRE = { x: WIDTH / 2, width: 156 }
const LINE = 15, ROW_PADDING = 10, HEADER = 30, GAP = 10, SPLIT_MIN = 5, LABEL_CHARS = 28, LABEL_LINES = 2
export type Side = 'left' | 'right'
export interface MapNode { child: CompanyChild; side: Side; y: number; height: number; lines: string[]; hub: string }
export interface MapHub { id: string; side: Side; y: number; headerY: number; label: string }
export interface MapMore { side: Side; y: number; label: string }
export interface MapLayout { nodes: MapNode[]; hubs: MapHub[]; more: MapMore[]; height: number }

/** Two label columns beside the company. A large country is split over both, small ones stay together. */
export function layoutChildren(groups: ChildGroup[]): MapLayout {
  const layout: MapLayout = { nodes: [], hubs: [], more: [], height: 0 }
  const y: Record<Side, number> = { left: 0, right: 0 }
  const place = (group: ChildGroup, items: CompanyChild[], side: Side, continued: boolean, last: boolean) => {
    const id = `${group.country}-${side}`, headerY = y[side] + HEADER / 2
    y[side] += HEADER
    const from = y[side]
    items.forEach((child) => {
      const lines = wrapName(displayName(child), LABEL_CHARS, LABEL_LINES), height = lines.length * LINE + ROW_PADDING
      layout.nodes.push({ child, side, y: y[side] + height / 2, height, lines, hub: id })
      y[side] += height
    })
    layout.hubs.push({ id, side, headerY, y: items.length ? (from + y[side]) / 2 : headerY, label: continued ? `${group.label}, continued` : `${group.label} · ${group.total}` })
    if (last && group.items.length < group.total) { layout.more.push({ side, y: y[side] + (LINE + ROW_PADDING) / 2, label: `${group.total - group.items.length} more in ${group.label}` }); y[side] += LINE + ROW_PADDING }
    y[side] += GAP
  }
  const rows = groups.reduce((sum, g) => sum + g.items.length, 0)
  for (const group of groups) {
    const side: Side = y.left <= y.right ? 'left' : 'right'
    const cut = Math.ceil(rows / 2)
    if (group.items.length > cut && group.items.length - cut >= SPLIT_MIN) {
      place(group, group.items.slice(0, cut), 'left', false, false)
      place(group, group.items.slice(cut), 'right', true, true)
    } else place(group, group.items, side, false, true)
  }
  layout.height = Math.max(y.left, y.right)
  return layout
}

const shorten = (text: string, max: number) => (text.length > max ? `${text.slice(0, max - 1).trimEnd()}…` : text)

/** Breaks a name into at most `lines` lines of about `max` characters. */
export function wrapName(text: string, max: number, lines: number) {
  const out: string[] = []
  for (const word of text.split(' ')) {
    const last = out[out.length - 1]
    if (last !== undefined && `${last} ${word}`.length <= max) out[out.length - 1] = `${last} ${word}`
    else out.push(word)
  }
  return (out.length > lines ? [...out.slice(0, lines - 1), out.slice(lines - 1).join(' ')] : out).map((line) => shorten(line, max))
}
