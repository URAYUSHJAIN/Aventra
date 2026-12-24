import { ExternalLink } from 'lucide-react'
import { services } from '../../data/services'
import { REPOSITORY_URL, docUrl } from '../../data/project'
import { useSyncExternalStore } from 'react'
import { useHealth } from '../../hooks/useHealth'
import { getMotionSetting, setMotionSetting, subscribeMotion, systemReducesMotion, type MotionSetting } from '../../utils/motion'
import { Scene3D } from '../visual/Scene3D'
import { Logo } from './Logo'

function ApiStatus() {
  const health = useHealth()
  const [tone, text] = health.status === 'loading' ? ['neutral', 'Checking API…'] : health.status === 'unreachable' ? ['negative', 'API unreachable'] : health.data.status === 'ok' ? ['positive', `API online · pipeline v${health.data.pipeline_version}`] : ['warning', 'API degraded']
  return <span className={`api-status tone-${tone}`} role="status"><i aria-hidden="true" />{text}</span>
}

const MOTION: Array<[MotionSetting, string]> = [['system', 'System'], ['on', 'On'], ['off', 'Off']]

/** How much the site moves. "On" and "Off" win over the setting of the device. */
function MotionControl() {
  const setting = useSyncExternalStore(subscribeMotion, getMotionSetting)
  const systemReduces = useSyncExternalStore(subscribeMotion, systemReducesMotion)
  return <fieldset className="motion-control"><legend>Motion</legend>
    <div>{MOTION.map(([value, text]) => <label key={value}><input type="radio" name="motion" value={value} checked={setting === value} onChange={() => setMotionSetting(value)} /><span>{text}</span></label>)}</div>
    {setting === 'system' && systemReduces && <small>Your device asks for less motion.</small>}
  </fieldset>
}

export function Footer() {
  return <footer className="site-footer">
    <Scene3D scene="terrain" variant="footer" className="footer-terrain" />
    <div className="wrap footer-grid">
      <div className="footer-brand">
        <Logo />
        <p className="footer-tagline">Detect hidden patterns.<br />Understand market risk.</p>
        <p className="footer-copy">An explainable financial-intelligence pipeline connecting market behaviour, news and risk with evidence.</p>
      </div>
      <nav className="footer-nav" aria-label="Footer navigation">
        <div><p className="eyebrow">PRODUCT</p><a href="/intelligence">Intelligence</a><a href="/today">Unusual today</a><a href="/alerts">Alerts</a><a href="/companies">Company families</a><a href="/replay">Event replay</a><a href="/news-analysis">Text sentiment</a></div>
        <div><p className="eyebrow">CAPABILITIES</p>{services.map((s) => <a key={s.number} href={s.href}>{s.title}</a>)}</div>
        <div><p className="eyebrow">PROJECT</p><a href="/about">About</a><a href="/research">Research</a><a href="/patent">Patent application</a><a href="/doc">Documentation</a><a href="/contact">Contact</a></div>
        <div><p className="eyebrow">RESOURCES</p><a href={REPOSITORY_URL} target="_blank" rel="noreferrer">Source code <ExternalLink size={11} aria-hidden="true" /></a><a href={docUrl('14_API_SPECIFICATION.md')} target="_blank" rel="noreferrer">API specification <ExternalLink size={11} aria-hidden="true" /></a><a href={docUrl('25_LIMITATIONS.md')} target="_blank" rel="noreferrer">Limitations <ExternalLink size={11} aria-hidden="true" /></a></div>
      </nav>
    </div>
    <div className="wrap footer-bottom">
      <span>© {new Date().getFullYear()} Aventra · B.Tech research project, ABES Engineering College</span>
      <span className="footer-disclaimer">Analytical signals, not financial advice or predictions.</span>
      <MotionControl />
      <ApiStatus />
    </div>
  </footer>
}
