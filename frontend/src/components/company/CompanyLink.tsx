import { Network } from 'lucide-react'

/** "Company family" for a listed company share; nothing for other classes. A plain link: the company is looked up only after the click.
 *  An ID such as XNSE:… does not tell shares from ETFs, so pass `assetClass` where it is known. */
export function CompanyLink({ instrumentId, assetClass, className = '' }: { instrumentId: string; assetClass?: string; className?: string }) {
  if (!/^X[A-Z]{3}:/.test(instrumentId) || (assetClass !== undefined && assetClass !== 'equity')) return null
  return <a className={`text-link company-link ${className}`.trim()} href={`/companies?instrument=${encodeURIComponent(instrumentId)}`}><Network size={14} aria-hidden="true" /> Company family</a>
}
