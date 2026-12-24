import { ArrowUpRight } from 'lucide-react'
import type { ReactNode, Ref } from 'react'
import type { CompanyFamily, CompanyParent, CompanySummary } from '../../types/api'
import { Badge } from '../common/Badge'
import { Button } from '../common/Button'
import { analysisHref, companyHref, confirmedBy, countryName, displayName, fmtDay, noParentText, NOT_IN_SOURCE, periodText, relationSentence, statusText } from './companyText'

const Fact = ({ label, children, quiet }: { label: string; children: ReactNode; quiet?: boolean }) => <div className={quiet ? 'is-quiet' : undefined}><dt>{label}</dt><dd>{children}</dd></div>

function Parent({ parent, onOpen }: { parent: CompanyParent; onOpen: (company: CompanySummary) => void }) {
  const { company, relation } = parent
  if (!company) return <>{noParentText(parent)}</>
  return <><a className="text-link" href={companyHref(company.lei)} onClick={(event) => { if (event.metaKey || event.ctrlKey || event.shiftKey) return; event.preventDefault(); onOpen(company) }}>{displayName(company)}</a>
    {relation && <span>{relationSentence(relation, displayName(company))}</span>}</>
}

/** Everything the register says about the open company, and plainly what it does not say. */
export function CompanyCard({ family, headingRef, onOpen }: { family: CompanyFamily; headingRef: Ref<HTMLHeadingElement>; onOpen: (company: CompanySummary) => void }) {
  const { company, parents } = family
  const relation = parents.direct.relation
  const sameParent = parents.direct.company?.lei === parents.ultimate.company?.lei && parents.direct.status === parents.ultimate.status && parents.direct.reason === parents.ultimate.reason
  return <section className="company-card" aria-labelledby="company-name">
    <header>
      <div><h1 id="company-name" ref={headingRef} tabIndex={-1} className="display-title">{displayName(company)}</h1>
        {company.readable_name && <p className="company-legal">Legal name: <span lang="und" dir="auto">{company.legal_name}</span></p>}
        <p className="company-badges"><Badge tone={company.status === 'ACTIVE' ? 'info' : 'warning'}>{statusText(company)}</Badge>{company.lei_status === 'LAPSED' && <Badge tone="warning">LEI not renewed</Badge>}</p></div>
      <div className="company-actions">{company.instrument_id ? <Button href={analysisHref(company.instrument_id)}>Open analysis</Button> : <p>No price data linked</p>}
        <a className="text-link" href={company.record_url} target="_blank" rel="noreferrer">GLEIF record <ArrowUpRight size={14} aria-hidden="true" /></a></div>
    </header>
    <dl className="company-facts">
      <Fact label="LEI"><code>{company.lei}</code></Fact>
      <Fact label="Registered in">{[company.city, countryName(company.country)].filter(Boolean).join(', ')}</Fact>
      <Fact label={sameParent ? 'Parent company' : 'Direct parent'}><Parent parent={parents.direct} onOpen={onOpen} /></Fact>
      {!sameParent && <Fact label="Top of the group"><Parent parent={parents.ultimate} onOpen={onOpen} /></Fact>}
      {relation && <><Fact label="Reported period">{periodText(relation)}</Fact><Fact label="Relation confirmed">{confirmedBy(relation)}</Fact><Fact label="Relation updated">{fmtDay(relation.last_update)}</Fact></>}
      <Fact label="Record updated">{fmtDay(company.last_update)}</Fact>
      <Fact label="Financials" quiet>{NOT_IN_SOURCE}</Fact>
      <Fact label="Ownership share" quiet>{NOT_IN_SOURCE}</Fact>
    </dl>
  </section>
}
