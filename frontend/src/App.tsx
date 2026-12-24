import { lazy, Suspense, useEffect, type ComponentType, type ReactNode } from 'react'
import { ErrorBoundary } from './components/common/ErrorBoundary'
import { Navbar } from './components/common/Navbar'
import { Footer } from './components/common/Footer'
import { ErrorState } from './components/intelligence/StateViews'
import { useRevealAll } from './hooks/useReveal'

// Every page is its own chunk, so a visitor downloads only the page that is open.
type Loader = () => Promise<ComponentType>
const capability = (name: 'fingerprint' | 'anomaly' | 'correlation' | 'risk'): Loader => () => import('./pages/CapabilityPage').then(({ CapabilityPage }) => () => <CapabilityPage capability={name} />)
const ROUTES: Record<string, Loader> = {
  '/': () => import('./pages/Home').then((m) => m.Home),
  '/news-analysis': () => import('./pages/NewsAnalysisPage').then((m) => m.NewsAnalysisPage),
  '/intelligence': () => import('./pages/IntelligencePage').then((m) => m.IntelligencePage),
  '/behavioural-fingerprint': capability('fingerprint'), '/anomaly-detection': capability('anomaly'), '/event-correlation': capability('correlation'), '/risk-evidence': capability('risk'),
  '/about': () => import('./pages/AboutPage').then((m) => m.AboutPage),
  '/research': () => import('./pages/ResearchPage').then((m) => m.ResearchPage),
  '/doc': () => import('./pages/DocPage').then((m) => m.DocPage),
  '/today': () => import('./pages/TodayPage').then((m) => m.TodayPage),
  '/replay': () => import('./pages/ReplayPage').then((m) => m.ReplayPage),
  '/alerts': () => import('./pages/AlertsPage').then((m) => m.AlertsPage),
  '/companies': () => import('./pages/CompaniesPage').then((m) => m.CompaniesPage),
  '/patent': () => import('./pages/PatentPage').then((m) => m.PatentPage),
  '/contact': () => import('./pages/ContactPage').then((m) => m.ContactPage),
}
const notFound: Loader = () => import('./pages/NotFoundPage').then((m) => m.NotFoundPage)
const asLazy = (load: Loader) => lazy(() => load().then((page) => ({ default: page })))
const PAGES = Object.fromEntries(Object.entries(ROUTES).map(([route, load]) => [route, asLazy(load)]))
const NotFoundPage = asLazy(notFound)
const currentPath = () => window.location.pathname.replace(/\/+$/, '') || '/'

// Every navigation is a full page load, so the page of this address is fetched before the first render. With React.lazy alone,
// React keeps its loading state for 300 ms (measured). If the download fails, the lazy version asks again and the ErrorBoundary reports it.
const firstPath = currentPath()
const FirstPage = await (ROUTES[firstPath] ?? notFound)().catch(() => null)

// Keeps more than a screen of height while a page chunk loads, so the footer stays out of sight and does not jump.
function PageLoading() { return <main id="main" className="page page-loading" aria-busy="true"><p className="sr-only" role="status">Loading page…</p></main> }

// Work that needs the page's own elements; runs once the chunk has arrived and the page is mounted.
function PageReady({ children }: { children: ReactNode }) {
  useRevealAll()
  useEffect(() => {      // the browser looked for #section before the page existed
    const target = window.location.hash ? document.getElementById(window.location.hash.slice(1)) : null
    target?.scrollIntoView?.({ behavior: 'instant' })
  }, [])
  return children
}

// Home-page anchors that became pages keep working (bookmarks, old links).
const LEGACY_ANCHORS: Record<string, string> = { '#about': '/about', '#contact': '/contact', '#how-it-works': '/about#how-it-works', '#why-aventra': '/about#why-aventra' }

export default function App() {
  const path = currentPath()
  const legacy = path === '/' ? LEGACY_ANCHORS[window.location.hash] : undefined
  const metadata: Record<string, [string, string]> = {
    '/': ['Aventra | Financial Market Intelligence', 'Understand what the market is really doing: behaviour, unusual patterns, news, cross-source events, risk and evidence in one explainable view.'],
    '/news-analysis': ['News Intelligence · Text Sentiment | Aventra', 'Measure the sentiment of financial text: a contextual signal, not a market prediction.'],
    '/intelligence': ['Intelligence | Aventra', 'Behavioural fingerprint, anomaly detection, news sentiment, cross-source correlation, risk and evidence for a selected instrument.'],
    '/behavioural-fingerprint': ['Behavioural Fingerprinting | Aventra', 'Compare an asset’s current behaviour with its adaptive behavioural baseline.'],
    '/anomaly-detection': ['Anomaly Detection | Aventra', 'Statistical, behavioural and Isolation Forest anomaly detection with contributing features.'],
    '/event-correlation': ['Cross-Source Correlation | Aventra', 'Market anomalies aligned in time with asset-linked financial news and sentiment.'],
    '/risk-evidence': ['Explainable Risk & Evidence | Aventra', 'A transparent risk signal with per-component contributions and a timestamped evidence chain.'],
    '/about': ['About | Aventra', 'Financial data is abundant. Context is not. What Aventra is, why it exists and how it approaches explainable market intelligence.'],
    '/research': ['Research & Methodology | Aventra', 'Research problem, methodology, evaluation, limitations and future work of the Aventra project.'],
    '/doc': ['Documentation | Aventra', 'Aventra publications and engineering documentation.'],
    '/today': ['Unusual Today | Aventra', 'Every analysed asset, ranked by how unusual its latest day is compared with its own limit. Daily data.'],
    '/replay': ['Event Replay | Aventra', 'Step through what Aventra’s rules said on each observation before a documented market event. A look back, not a forecast.'],
    '/alerts': ['Alerts | Aventra', 'Unusual days found by finished analyses, each with its reasons. Daily data, not a tick-by-tick feed.'],
    '/companies': ['Company Families | Aventra', 'Search a company and explore its parents and reported subsidiaries, with sources and dates from the public GLEIF register.'],
    '/patent': ['Patent Application | Aventra', 'Application 202611136513, published and not granted: which claimed elements run in Aventra and which do not.'],
    '/contact': ['Contact | Aventra', 'Get in touch with the Aventra team at ABES Engineering College.'],
  }
  const [title, description] = metadata[path] ?? ['Page not found | Aventra', 'The requested Aventra page could not be found.']
  useEffect(() => { if (legacy) window.location.replace(legacy) }, [legacy])
  useEffect(() => { document.title = title; document.querySelector('meta[name="description"]')?.setAttribute('content', description); document.querySelector('meta[property="og:title"]')?.setAttribute('content', title); document.querySelector('meta[property="og:description"]')?.setAttribute('content', description) }, [title, description])
  const Page = (path === firstPath && FirstPage) || (PAGES[path] ?? NotFoundPage)
  return <><a className="skip-link" href="#main">Skip to content</a><Navbar />
    <ErrorBoundary resetKey={path} fallback={() => <main id="main" className="page page-loading"><div className="wrap"><ErrorState message="This page could not be shown." onRetry={() => window.location.reload()} /></div></main>}>
      <Suspense fallback={<PageLoading />}><PageReady><Page /></PageReady></Suspense>
    </ErrorBoundary><Footer /></>
}
