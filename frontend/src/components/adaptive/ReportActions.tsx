import { useEffect, useState } from 'react'
import { Check, Download, Printer } from 'lucide-react'
import type { Assessment, Intelligence, MarketAlert } from '../../types/api'
import { CopyButton, SwapLabel } from '../common/CopyButton'
import { alertDayHref } from './AlertCard'

/** The stored values behind one alert, exactly as the API returned them. */
export function buildReport(data: Intelligence, alert: MarketAlert, assessment: Assessment | null) {
  return {
    report: 'Aventra evidence report', run_id: data.run_id, instrument_id: data.instrument_id, generated_at: data.generated_at, pipeline_version: data.pipeline_version, versions: data.versions,
    data_source: data.data_source, notice: data.adaptive?.notice ?? null, alert, assessment, disclaimer: data.disclaimer,
  }
}

function download(name: string, content: unknown) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(content, null, 2)], { type: 'application/json' }))
  const link = Object.assign(document.createElement('a'), { href: url, download: name })
  document.body.append(link)
  link.click()
  link.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1_000)
}

/** Prints only the alert card (styles/adaptive.css, `.print-alert`). */
function printAlert() {
  const root = document.documentElement
  root.classList.add('print-alert')
  window.addEventListener('afterprint', () => root.classList.remove('print-alert'), { once: true })
  window.print()
}

export function ReportActions({ data, alert, assessment }: { data: Intelligence; alert: MarketAlert; assessment: Assessment | null }) {
  const [started, setStarted] = useState(false)      // the page cannot know whether the browser saved the file, only that the download started
  useEffect(() => {
    if (!started) return
    const timer = setTimeout(() => setStarted(false), 2_000)
    return () => clearTimeout(timer)
  }, [started])
  return <span className="report-actions">
    <button type="button" className={`chip-button${started ? ' is-done' : ''}`} onClick={() => { download(`aventra-${alert.alert_id}.json`, buildReport(data, alert, assessment)); setStarted(true) }}>{started ? <Check size={13} aria-hidden="true" /> : <Download size={13} aria-hidden="true" />} <SwapLabel on={started} idle="Download JSON" done="Download started" /></button>
    <CopyButton text={new URL(alertDayHref(alert), window.location.origin).href} label="Copy link to this day" />
    <button type="button" className="chip-button" onClick={printAlert}><Printer size={13} aria-hidden="true" /> Print report</button>
    <span role="status" className="sr-only">{started ? 'Download started.' : ''}</span>
  </span>
}
