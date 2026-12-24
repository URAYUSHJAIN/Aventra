import type { CompanySource as Source } from '../../types/api'
import { fmtDay } from './companyText'

export function StaleNotice({ source }: { source: Source }) {
  return source.stale ? <p className="state-inline" role="status">The register cannot be reached right now. This is the copy stored on {fmtDay(source.fetched_at)}; newer changes are missing.</p> : null
}

/** Source, data date, licence and what the source cannot give. */
export function CompanySource({ source }: { source: Source }) {
  return <section className="company-source" aria-labelledby="company-source-title">
    <h2 id="company-source-title">Source and limits</h2>
    <p>Data of <a href={source.url} target="_blank" rel="noreferrer">{source.name}</a>, dated {fmtDay(source.data_date)}, read on {fmtDay(source.fetched_at)}. Licence: <a href={source.licence_url} target="_blank" rel="noreferrer">{source.licence}</a>.</p>
    <ul>{source.limits.map((limit) => <li key={limit}>{limit}</li>)}</ul>
  </section>
}
