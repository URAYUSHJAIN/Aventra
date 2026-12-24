import { ClosingCta } from '../components/home/ClosingCta'
import { Hero } from '../components/home/Hero'
import { IntelligencePreview } from '../components/home/IntelligencePreview'
import { LiveMarketData } from '../components/home/LiveMarketData'
import { Services } from '../components/home/Services'
import { useApiResource } from '../hooks/useApiResource'
import { getWatchlist } from '../services/intelligenceApi'

export function Home() {
  const watchlist = useApiResource((signal) => getWatchlist(signal), [])      // one request, shared by the monitor and the preview
  return <main id="main" className="page-home"><Hero /><LiveMarketData watchlist={watchlist.state} /><IntelligencePreview watchlist={watchlist.state} onRetryWatchlist={watchlist.reload} /><Services /><ClosingCta /></main>
}
