import { ArrowRight } from 'lucide-react'
import { useState } from 'react'
import { useHealth } from '../../hooks/useHealth'
import { Button } from '../common/Button'
import { GlobalSearch } from '../search/GlobalSearch'
import { Scene3D } from '../visual/Scene3D'
import { AnswerCard } from './AnswerCard'

// Example search terms only: selecting one fills the search; no values are shown or implied. All of them have data without a provider key.
const EXAMPLES = ['BTC', 'ETH', 'USDINR', 'EURUSD']

export function Hero() {
  const [seed, setSeed] = useState({ query: '', clicks: 0 })      // `clicks` remounts the search, so the same example works again
  const health = useHealth()
  const masterSize = health.status === 'ok' ? health.data.instrument_master_size : null
  return <section id="home" className="hero" aria-labelledby="hero-title">
    <div className="wrap hero-grid">
      <div className="hero-copy">
        <p className="eyebrow">FINANCIAL INTELLIGENCE PLATFORM</p>
        <h1 id="hero-title" className="display-title hero-title">Is today unusual for this asset? <em>See why.</em></h1>
        <p className="hero-lead">Aventra compares each day with the same asset’s own past, flags unusual days and shows what drove the score. Daily data. Not financial advice.</p>
        <div className="hero-search">
          <GlobalSearch key={seed.clicks} size="large" initialQuery={seed.query} autoFocus={seed.query !== ''} placeholder="Search Bitcoin, USD/INR…" />
          <div className="hero-examples"><span>Try</span>{EXAMPLES.map((example) => <button type="button" key={example} onClick={() => setSeed((s) => ({ query: example, clicks: s.clicks + 1 }))} aria-label={`Search for ${example}`}>{example}</button>)}</div>
        </div>
        <div className="hero-actions">
          <Button href="/intelligence" size="lg">Explore Intelligence <ArrowRight size={16} aria-hidden="true" /></Button>
          <Button href="/about#how-it-works" variant="ghost" size="lg">How it works</Button>
        </div>
        {masterSize ? <p className="hero-fact"><b>{masterSize.toLocaleString()}</b> instruments in the Instrument Master · analysed only where a permitted provider supplies real data</p>
          : <p className="hero-fact">Analysed only where a permitted provider supplies real data</p>}
      </div>
      <div className="hero-visual">
        <Scene3D scene="field" tracking="section" />
        <AnswerCard />
        <p className="visual-caption">Illustrative: a behavioural baseline, a local deviation and a return to equilibrium. Not market data.</p>
      </div>
    </div>
    <a className="scroll-cue" href="#market">Scroll to explore<span aria-hidden="true" /></a>
  </section>
}
