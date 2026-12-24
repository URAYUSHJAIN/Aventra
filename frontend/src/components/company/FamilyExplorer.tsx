import { ArrowUpRight, Search } from 'lucide-react'
import { useMemo, useState, type MouseEvent } from 'react'
import type { CompanyChild, CompanyFamily, CompanySummary } from '../../types/api'
import { Panel } from '../common/Panel'
import { EmptyState } from '../intelligence/StateViews'
import { analysisHref, companyHref, confirmedShort, displayName, fmtDay, periodText, possessive, relationSentence } from './companyText'
import { FIRST_VIEW, groupChildren } from './familyLayout'
import { FamilyMap } from './FamilyMap'

type Open = (company: CompanySummary) => void
const plural = (count: number, one: string, many: string) => `${count.toLocaleString()} ${count === 1 ? one : many}`

function ChildRow({ child, active, onActive, onOpen }: { child: CompanyChild; active: boolean; onActive: (lei: string | null) => void; onOpen: Open }) {
  const open = (event: MouseEvent) => { if (event.metaKey || event.ctrlKey || event.shiftKey) return; event.preventDefault(); onOpen(child) }
  return <li className={`family-row${active ? ' is-active' : ''}`} onMouseEnter={() => onActive(child.lei)} onMouseLeave={() => onActive(null)}>
    <a className="family-row-open" href={companyHref(child.lei)} onClick={open} onFocus={() => onActive(child.lei)} onBlur={() => onActive(null)}>
      <strong>{displayName(child)}</strong>
      {child.readable_name && <span lang="und" dir="auto">{child.legal_name}</span>}
      <small>{[child.city ?? 'City not stated', child.relation ? `accounts up to ${fmtDay(child.relation.period_end)}` : 'relation details not stated', child.relation && confirmedShort(child.relation), child.status !== 'ACTIVE' && 'no longer active'].filter(Boolean).join(' · ')}</small>
    </a>
    {child.instrument_id && <a className="family-row-analysis" href={analysisHref(child.instrument_id)} aria-label={`Open analysis of ${displayName(child)}`}>Open analysis <ArrowUpRight size={13} aria-hidden="true" /></a>}
  </li>
}

/** Subsidiaries as a map (wide screens) and as a list with the same content, with one filter for both. */
export function FamilyExplorer({ family, onOpen }: { family: CompanyFamily; onOpen: Open }) {
  const [filter, setFilter] = useState(''), [all, setAll] = useState(false), [active, setActive] = useState<string | null>(null)
  const { children, counts, parents } = family
  const name = displayName(family.company)
  const groups = useMemo(() => groupChildren(children, filter, all || filter.trim() !== ''), [children, filter, all])
  const found = groups.reduce((sum, g) => sum + g.total, 0), shown = groups.reduce((sum, g) => sum + g.items.length, 0)
  const withData = children.filter((c) => c.instrument_id).length
  const hovered = children.find((c) => c.lei === active)
  const parent = [parents.direct, parents.ultimate].find((p) => p.company?.lei === active)
  const caption = hovered ? <><strong>{displayName(hovered)}:</strong> {hovered.relation ? <>{relationSentence(hovered.relation, name)} Reported for {periodText(hovered.relation)}, {confirmedShort(hovered.relation)}.</> : 'Details of the relation are not stated.'}</>
    : parent?.company ? <><strong>{name}:</strong> {parent.relation ? <>{relationSentence(parent.relation, displayName(parent.company))} Reported for {periodText(parent.relation)}, {confirmedShort(parent.relation)}.</> : 'Details of the relation are not stated.'}</>
      : <>Each line means that a subsidiary’s accounts are included in {possessive(name)} group accounts. Point at a company to see its line, or select it to open its own family.</>

  return <Panel eyebrow="COMPANY FAMILY" titleId="family-title" className="family-panel" title={counts.direct_children === 0 ? 'No subsidiaries reported' : plural(counts.direct_children, 'direct subsidiary', 'direct subsidiaries')}>
    {counts.direct_children > 0 && <p className="family-lead">{counts.ultimate_children !== null && counts.ultimate_children > 0 && <>{plural(counts.ultimate_children, 'company names', 'companies name')} {name} as the top of the group. </>}
      {withData > 0 ? `${withData} of the ${children.length}${family.truncated ? ' loaded' : ''} ${withData === 1 ? 'is a listed share' : 'are listed shares'} in Aventra and come${withData === 1 ? 's' : ''} first within ${withData === 1 ? 'its' : 'their'} country.` : 'None of them is linked to a listed share in Aventra.'}
      {family.truncated && ` The register has ${counts.direct_children.toLocaleString()}; only ${children.length} are loaded here.`}</p>}
    {children.length === 0 && <EmptyState message="No company in this register names it as its direct parent. It may still have subsidiaries: those without an LEI, or that did not report their parent, are not listed." />}
    {children.length > FIRST_VIEW / 2 && <div className="family-tools">
      <label className="search-field"><Search size={16} aria-hidden="true" /><span className="sr-only">Filter subsidiaries by name</span><input type="search" value={filter} placeholder="Filter by name" onChange={(event) => setFilter(event.target.value)} /></label>
      <p role="status">{filter.trim() ? `${found} of ${children.length} match` : `${shown} of ${children.length} shown`}</p>
      {children.length > FIRST_VIEW && !filter.trim() && <button type="button" className="chip-button" aria-expanded={all} onClick={() => setAll(!all)}>{all ? 'Show fewer' : `Show all ${children.length}`}</button>}
    </div>}
    {(children.length > 0 || parents.direct.company || parents.ultimate.company) && <div className={`family-views${children.length === 0 ? ' is-map-only' : ''}`}>
      <figure className="family-figure">
        <figcaption>{caption}</figcaption>
        <FamilyMap family={family} groups={groups} active={active} onActive={setActive} onOpen={onOpen} onShowAll={() => setAll(true)} />
        {withData > 0 && <p className="family-legend"><i className="has-data" aria-hidden="true" /> listed share in Aventra <i aria-hidden="true" /> no price data linked</p>}
      </figure>
      {children.length > 0 && <div className="family-list" role="region" aria-label="List of subsidiaries">
        {groups.map((group) => <section key={group.country}><h3>{group.label} <span>{group.total}</span></h3>
          <ul>{group.items.map((child) => <ChildRow key={child.lei} child={child} active={child.lei === active} onActive={setActive} onOpen={onOpen} />)}</ul></section>)}
        {found === 0 && <EmptyState message="No subsidiary with this name in the list." />}
        {shown < found && <button type="button" className="chip-button family-all" onClick={() => setAll(true)}>Show all {found}</button>}
      </div>}
    </div>}
  </Panel>
}
