import { ArrowRight, ArrowUpRight, FileText, Landmark, ScrollText } from 'lucide-react'
import { PATENT } from '../data/patentClaims'
import { ENGINEERING_DOCS, EXPERIMENTS_URL, REPOSITORY_URL, docUrl } from '../data/project'

// Statuses follow publications/README.md. The papers are not out yet, so nothing is linked for them.
const PUBLICATIONS: Array<{ kind: string; title: string; text: string; status: string; icon: typeof Landmark; href?: string }> = [
  { kind: 'PATENT APPLICATION', title: PATENT.title, text: `Application ${PATENT.number}, ${PATENT.applicant}. Filed ${PATENT.filed}, published ${PATENT.published}.`, status: PATENT.standing, icon: Landmark, href: '/patent' },
  { kind: 'RESEARCH PAPER', title: 'Aventra: An Adaptive Multi-Source Financial Intelligence Framework for Behavioural Anomaly Detection and Evidence-Oriented Risk Analysis', text: 'The method and its evaluation.', status: 'In progress, coming soon', icon: ScrollText },
  { kind: 'REVIEW PAPER', title: 'AI-Based Approaches for Financial Market Anomaly Detection: A Review of Methods, Trends, and Challenges', text: 'A review of earlier work in the field.', status: 'To be published soon in the AICTE Journal of ATG', icon: FileText },
]

export function DocPage() {
  return <main id="main" className="page page-doc">
    <header className="wrap doc-opening">
      <p className="eyebrow">DOCUMENTATION</p>
      <h1 className="display-title">Documentation &amp; <em>research.</em></h1>
      <p className="section-intro">Publications for the Aventra project, and the engineering documentation that describes the system exactly as it is implemented.</p>
    </header>
    <section className="wrap" aria-labelledby="publications-title">
      <h2 id="publications-title" className="sr-only">Publications</h2>
      <ul className="publications">{PUBLICATIONS.map(({ kind, title, text, status, href, icon: Icon }) => <li key={kind} className="publication">
        <div className="publication-card">
          <span className="publication-kind">{kind}</span>
          <Icon size={26} aria-hidden="true" />
          <h3>{title}</h3>
          <p>{text}</p>
          <span className="coming-soon">{status}</span>
          {href && <a className="text-link" href={href}>See the claims and what runs <ArrowRight size={14} aria-hidden="true" /></a>}
        </div>
      </li>)}</ul>
    </section>
    <section className="wrap doc-engineering" aria-labelledby="engineering-title">
      <div className="doc-engineering-head"><h2 id="engineering-title" className="display-title small">Engineering documentation</h2><p className="section-intro">Maintained with the code in the public repository.</p></div>
      <ul className="doc-list">{ENGINEERING_DOCS.map((doc) => <li key={doc.file}><a href={docUrl(doc.file)} target="_blank" rel="noreferrer"><span className="doc-file">{doc.file.slice(0, 2)}</span><div><strong>{doc.title}</strong><p>{doc.summary}</p></div><ArrowUpRight size={16} aria-hidden="true" /></a></li>)}
        <li><a href={EXPERIMENTS_URL} target="_blank" rel="noreferrer"><span className="doc-file">EX</span><div><strong>Experiment records</strong><p>EXP-01 to EXP-07 results as JSON and Markdown, with commands and seeds.</p></div><ArrowUpRight size={16} aria-hidden="true" /></a></li>
        <li><a href={REPOSITORY_URL} target="_blank" rel="noreferrer"><span className="doc-file">GH</span><div><strong>Source repository</strong><p>The full code: ML pipeline, Flask API and this frontend.</p></div><ArrowUpRight size={16} aria-hidden="true" /></a></li>
      </ul>
    </section>
  </main>
}
