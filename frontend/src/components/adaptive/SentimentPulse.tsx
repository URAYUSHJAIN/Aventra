import { useState } from 'react'
import { Check, CircleHelp, X } from 'lucide-react'
import type { SentimentDynamics } from '../../types/api'
import { fmtDateTime, fmtScore, fmtSigned } from '../../utils/format'
import { safeUrl } from '../../utils/url'
import { readable } from '../../utils/verdict'
import { Badge } from '../common/Badge'
import { Metric } from '../common/Metric'
import { NotValidatedBadge } from './common'

const SOURCE_TEXT: Record<string, string> = { alpha_vantage_news: 'Alpha Vantage news', gdelt_gal: 'The GDELT Project', gdelt: 'The GDELT Project' }
const sentence = (reason: string | null | undefined, fallback: string) => (reason && !/^[a-z_]+$/.test(reason) ? readable(reason) : fallback)
const FIRST_ARTICLES = 5
const EMPTY: Record<string, string> = {
  unavailable: 'News tone over time is unavailable: no permitted news source covers this instrument.', no_relevant_news: 'No relevant news was found, so there is no news tone to follow.',
  insufficient_history: 'There is not enough news history yet to follow the tone over time.', not_available: 'News tone over time is not available in this version.',
}
const tone = (value: number | null | undefined) => (value === null || value === undefined || Math.abs(value) < 0.05 ? 'neutral' : value > 0 ? 'positive' : 'negative')

/** A day the source did not search has an unknown number of articles (null); that is not a day without articles. */
function dayText({ polarity, articles }: NonNullable<SentimentDynamics['series']>[number]) {
  if (articles === null) return polarity === null ? 'not searched' : `${fmtSigned(polarity)}, day not fully searched`
  const count = articles === 0 ? 'no articles' : `${articles} article${articles === 1 ? '' : 's'}`
  return polarity === null ? articles === 0 ? count : `${count}, tone unavailable` : `${fmtSigned(polarity)}, ${count}`
}

function PolarityBars({ series }: { series: NonNullable<SentimentDynamics['series']> }) {
  return <figure className="polarity" role="img" aria-label={`News tone by day: ${series.map((p) => `${fmtDateTime(p.at)} ${dayText(p)}`).join('; ')}`}>
    <div aria-hidden="true">{series.map((p) => <span key={p.at} className={p.articles === null ? 'is-unsearched' : undefined} title={`${fmtDateTime(p.at)}: ${dayText(p)}`}>
      {p.polarity !== null && <b className={p.polarity >= 0 ? 'up' : 'down'} style={{ height: `${Math.min(1, Math.abs(p.polarity)) * 50}%` }} />}</span>)}</div>
    <figcaption className="chart-caption"><span>{fmtDateTime(series[0].at)}</span><span>above the line: positive{series.some((p) => p.articles === null) && ' · striped: not searched'}</span><span>{fmtDateTime(series[series.length - 1].at)}</span></figcaption>
  </figure>
}

// How the tone and the amount of news change. Separate from correlation and risk, which never use this block.
export function SentimentPulse({ sentiment }: { sentiment: SentimentDynamics }) {
  const { volume, pump_pattern: pump, series = [], articles = [], coverage } = sentiment
  const credit = typeof sentiment.attribution === 'string' ? { text: sentiment.attribution, url: null } : sentiment.attribution
  const creditUrl = safeUrl(credit?.url), gdelt = /gdelt/i.test(sentiment.source ?? '') || articles.length > 0
  const sourceName = SOURCE_TEXT[sentiment.source ?? ''] ?? sentiment.source?.replace(/_/g, ' ') ?? ''
  const ready = sentiment.status === 'ok'
  const [all, setAll] = useState(false)
  return <div className="pulse">
    <div className="pulse-head"><h3>News tone over time</h3><NotValidatedBadge /></div>
    {!ready ? <p className="empty-note" role="status">{sentence(sentiment.reason, EMPTY[sentiment.status] ?? EMPTY.unavailable)}</p> : <>
      <div className="pulse-metrics">
        <Metric label="Tone, last 72 h" value={fmtSigned(sentiment.polarity)} sub={`${sentiment.articles_72h ?? 'n/a'} articles · −1 to +1`} tone={tone(sentiment.polarity)} />
        <Metric label="Change in a day" value={fmtSigned(sentiment.velocity_per_day)} sub={sentiment.velocity_per_day === null || sentiment.velocity_per_day === undefined ? 'needs news on both days' : undefined} tone={tone(sentiment.velocity_per_day)} />
        <Metric label="News volume" value={volume?.status === 'ok' ? volume.spike ? 'Spike' : 'Usual' : 'n/a'} tone={volume?.status === 'ok' && volume.spike ? 'warning' : undefined}
          sub={volume?.status === 'ok' ? `${volume.current ?? 'n/a'} in ${volume.bin_hours ?? 'n/a'} h; usual ${fmtScore(volume.baseline_mean, 1)}, spike from ${fmtScore(volume.limit, 1)}` : 'not enough earlier news to compare'} />
      </div>
      {series.length > 1 && <PolarityBars series={series} />}
      {pump && <div className="pump"><h3>Pump-pattern checklist: {pump.met} of {pump.of} met</h3>
        <ul>{pump.conditions.map((c) => <li key={c.name} className={c.met ? 'is-met' : ''}>{c.met === null ? <CircleHelp size={14} aria-hidden="true" /> : c.met ? <Check size={14} aria-hidden="true" /> : <X size={14} aria-hidden="true" />}<span>{c.label}</span><small>{c.met === null ? 'unknown' : c.met ? 'met' : 'not met'}</small></li>)}</ul>
        <p className="note">A list of conditions, not a detection. Ordinary news can meet them too.</p></div>}
    </>}
    {articles.length > 0 && <><h3>Headlines seen by GDELT</h3>
      <ul className="news-list pulse-articles is-columns">{(all ? articles : articles.slice(0, FIRST_ARTICLES)).map((a, i) => { const url = safeUrl(a.url), score = typeof a.sentiment === 'number' ? a.sentiment : a.sentiment?.sentiment_score
        return <li key={`${a.url ?? a.headline}-${i}`}><div className="news-meta"><span>{a.source ?? 'Unknown source'}</span><span>seen by GDELT <time dateTime={a.seen_at}>{fmtDateTime(a.seen_at)}</time></span></div>
          {url ? <a href={url} target="_blank" rel="noreferrer">{a.headline}</a> : <p>{a.headline}</p>}
          <div className="news-tags">{typeof score === 'number' ? <Badge tone={tone(score)}>tone {fmtSigned(score)}</Badge> : <Badge>tone unavailable</Badge>}</div></li> })}</ul>
      {!all && articles.length > FIRST_ARTICLES && <button type="button" className="chip-button news-more" onClick={() => setAll(true)}>Show all {articles.length} headlines</button>}</>}
    {(ready || articles.length > 0) && <p className="note">{sentiment.source && !credit?.text.includes(sourceName) ? `Source: ${sourceName}. ` : ''}{credit && (creditUrl ? <><a className="inline-link" href={creditUrl} target="_blank" rel="noreferrer">{credit.text}</a>. </> : `${credit.text}. `)}
      {coverage && `Covers ${fmtDateTime(coverage.from)} to ${fmtDateTime(coverage.to)}. `}{gdelt && 'GDELT times are when its crawler saw a page, not when it was published. '}This block is not part of the correlation or risk result.</p>}
  </div>
}
