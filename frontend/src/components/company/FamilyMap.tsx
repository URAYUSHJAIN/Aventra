import { useMemo, useRef, useState, type KeyboardEvent, type MouseEvent } from 'react'
import type { CompanyFamily, CompanySummary } from '../../types/api'
import { companyHref, displayName } from './companyText'
import { CENTRE, layoutChildren, WIDTH, wrapName, type ChildGroup, type Side } from './familyLayout'

const LABEL_X: Record<Side, number> = { left: 222, right: WIDTH - 222 }
const DOT_X: Record<Side, number> = { left: 234, right: WIDTH - 234 }
const HUB_X: Record<Side, number> = { left: CENTRE.x - CENTRE.width / 2 - 16, right: CENTRE.x + CENTRE.width / 2 + 16 }
const PARENT_HEIGHT = 62, PARENT_STEP = 92, LINE = 16

interface Props { family: CompanyFamily; groups: ChildGroup[]; active: string | null; onActive: (lei: string | null) => void; onOpen: (company: CompanySummary) => void; onShowAll: () => void }

// The company in the middle, its parents above, its subsidiaries by country on both sides. The list beside it has the same content.
export function FamilyMap({ family, groups, active, onActive, onOpen, onShowAll }: Props) {
  const layout = useMemo(() => layoutChildren(groups), [groups])
  const svg = useRef<SVGSVGElement>(null)
  const [stop, setStop] = useState<string | null>(null)      // one tab stop for the whole map; arrow keys move inside it
  const { direct, ultimate } = family.parents
  const same = direct.company && direct.company.lei === ultimate.company?.lei
  const parents = [
    ...(ultimate.company && !same ? [{ company: ultimate.company, role: 'TOP OF THE GROUP' }] : []),
    ...(direct.company ? [{ company: direct.company, role: same ? 'PARENT COMPANY' : 'DIRECT PARENT' }] : []),
  ]
  const centreName = wrapName(displayName(family.company), 17, 4)
  const centreHeight = centreName.length * LINE + 24
  const parentSpace = parents.length ? parents.length * PARENT_STEP : 40
  const centreY = Math.max(parentSpace + centreHeight / 2 + 6, Math.min(layout.height / 2, 300))
  const top = Math.max(0, centreY - layout.height / 2)      // a short family sits level with its company
  const height = Math.max(top + layout.height, centreY + centreHeight / 2) + 8
  const parentY = (index: number) => centreY - centreHeight / 2 - (parents.length - index) * PARENT_STEP + PARENT_HEIGHT / 2 + 6
  const order = [...parents.map((p) => p.company.lei), ...layout.nodes.map((n) => n.child.lei)]
  const tabStop = stop && order.includes(stop) ? stop : order[0]
  const activeHub = layout.nodes.find((n) => n.child.lei === active)?.hub

  const node = (company: CompanySummary) => ({
    href: companyHref(company.lei), 'data-lei': company.lei, tabIndex: company.lei === tabStop ? 0 : -1,
    onClick: (event: MouseEvent) => { if (event.metaKey || event.ctrlKey || event.shiftKey) return; event.preventDefault(); onOpen(company) },
    onMouseEnter: () => onActive(company.lei), onMouseLeave: () => onActive(null),
    onFocus: () => { setStop(company.lei); onActive(company.lei) }, onBlur: () => onActive(null),
  })
  const onKey = (event: KeyboardEvent) => {
    const at = order.indexOf((event.target as Element).closest('[data-lei]')?.getAttribute('data-lei') ?? '')
    const to = { ArrowDown: at + 1, ArrowRight: at + 1, ArrowUp: at - 1, ArrowLeft: at - 1, Home: 0, End: order.length - 1 }[event.key]
    if (at < 0 || to === undefined) return
    event.preventDefault()
    svg.current?.querySelector<SVGAElement>(`[data-lei="${order[Math.min(Math.max(to, 0), order.length - 1)]}"]`)?.focus()
  }

  return <svg ref={svg} className="family-map" viewBox={`0 0 ${WIDTH} ${height}`} role="group" aria-label={`Map of the companies connected to ${displayName(family.company)}. Use the arrow keys to move. The list has the same companies.`} onKeyDown={onKey}>
    <g className="map-links" aria-hidden="true">
      {layout.hubs.map((hub) => <path key={hub.id} className={hub.id === activeHub ? 'is-active' : ''} d={`M${CENTRE.x + (hub.side === 'left' ? -1 : 1) * CENTRE.width / 2} ${centreY} Q${HUB_X[hub.side]} ${centreY} ${HUB_X[hub.side]} ${centreY + Math.sign(top + hub.y - centreY) * Math.min(14, Math.abs(top + hub.y - centreY))} V${top + hub.y}`} />)}
      {layout.nodes.map(({ child, side, y, hub }) => {
        const from = top + layout.hubs.find((h) => h.id === hub)!.y, to = top + y, middle = (HUB_X[side] + DOT_X[side]) / 2
        return <path key={child.lei} className={child.lei === active ? 'is-active' : ''} d={`M${HUB_X[side]} ${from}C${middle} ${from} ${middle} ${to} ${DOT_X[side]} ${to}`} />
      })}
      {parents.map(({ company }, i) => <path key={company.lei} className={`map-parent-link${company.lei === active ? ' is-active' : ''}`} d={`M${CENTRE.x} ${parentY(i) + PARENT_HEIGHT / 2}V${i + 1 < parents.length ? parentY(i + 1) - PARENT_HEIGHT / 2 : centreY - centreHeight / 2}`} />)}
    </g>
    {parents.length === 0 && <text className="map-quiet" x={CENTRE.x} y={centreY - centreHeight / 2 - 16} textAnchor="middle">No parent company shown</text>}
    {parents.map(({ company, role }, i) => <a key={company.lei} {...node(company)} className={`map-parent${company.lei === active ? ' is-active' : ''}`} aria-label={`${displayName(company)}, ${role.toLowerCase()}`}>
      <rect x={CENTRE.x - CENTRE.width / 2} y={parentY(i) - PARENT_HEIGHT / 2} width={CENTRE.width} height={PARENT_HEIGHT} rx="10" />
      <text className="map-role" x={CENTRE.x} y={parentY(i) - 13} textAnchor="middle">{role}</text>
      <text textAnchor="middle">{wrapName(displayName(company), 18, 2).map((line, at) => <tspan key={at} x={CENTRE.x} y={parentY(i) + 5 + at * 15}>{line}</tspan>)}</text>
    </a>)}
    <g className="map-centre">
      <rect x={CENTRE.x - CENTRE.width / 2} y={centreY - centreHeight / 2} width={CENTRE.width} height={centreHeight} rx="12" />
      <text textAnchor="middle">{centreName.map((line, i) => <tspan key={i} x={CENTRE.x} y={centreY - centreHeight / 2 + 12 + LINE * (i + .75)}>{line}</tspan>)}</text>
    </g>
    <g transform={`translate(0 ${top})`}>
    {layout.hubs.map((hub) => <g key={hub.id} className="map-country" aria-hidden="true"><text x={LABEL_X[hub.side]} y={hub.headerY + 4} textAnchor={hub.side === 'left' ? 'end' : 'start'}>{hub.label}</text><circle cx={HUB_X[hub.side]} cy={hub.y} r="3" /></g>)}
    {layout.nodes.map(({ child, side, y, height, lines }) => <a key={child.lei} {...node(child)} className={`map-node${child.instrument_id ? ' has-data' : ''}${child.lei === active ? ' is-active' : ''}`} aria-label={displayName(child)}>
      <title>{displayName(child)}</title>
      <rect x={side === 'left' ? 0 : DOT_X.right - 8} y={y - height / 2} width={DOT_X.left + 8} height={height} rx="6" />
      <circle cx={DOT_X[side]} cy={y} r="4" />
      <text textAnchor={side === 'left' ? 'end' : 'start'}>{lines.map((line, at) => <tspan key={at} x={LABEL_X[side]} y={y + 4.5 + (at - (lines.length - 1) / 2) * 15}>{line}</tspan>)}</text>
    </a>)}
    {layout.more.map((more) => <g key={more.label} className="map-more" aria-hidden="true" onClick={onShowAll}><rect x={more.side === 'left' ? 0 : DOT_X.right - 8} y={more.y - 12.5} width={DOT_X.left + 8} height="25" rx="6" /><text x={LABEL_X[more.side]} y={more.y + 4.5} textAnchor={more.side === 'left' ? 'end' : 'start'}>{more.label}</text></g>)}
    </g>
  </svg>
}
