import type { InstrumentSummary } from '../../types/api'
import { EXCHANGE_LABEL } from '../../utils/format'

// Names for tickers of exchange pairs ("BTC / USD"), where the listing gives no full name. A missing ticker is shown as it is.
const COIN_NAME: Record<string, string> = { BTC: 'Bitcoin', ETH: 'Ether', SOL: 'Solana', XRP: 'XRP', BNB: 'BNB', DOGE: 'Dogecoin', ADA: 'Cardano', LTC: 'Litecoin' }
const STABLECOIN_NAME: Record<string, string> = { USDT: 'Tether (USDT)', USDC: 'USD Coin (USDC)' }

/** "US dollars", "Indian rupees" (or "US dollar" for one); an unknown code stays a code. */
export function currencyName(code: string, count = 2) {
  if (STABLECOIN_NAME[code]) return STABLECOIN_NAME[code]
  try {
    return new Intl.NumberFormat('en', { style: 'currency', currency: code, currencyDisplay: 'name' }).formatToParts(count).find((part) => part.type === 'currency')?.value ?? code
  } catch { return code }
}

/** Second line of a search result: what exactly is priced, and where. "Bitcoin in US dollars · Binance". */
export function describeInstrument({ asset_class, name, symbol, exchange, currency, status, capabilities }: InstrumentSummary) {
  const place = exchange ? EXCHANGE_LABEL[exchange] ?? exchange : null
  const pair = asset_class === 'forex' ? /^([A-Z]{3})([A-Z]{3})$/.exec(symbol) : null
  const base = name.includes(' / ') ? name.split(' / ')[0] : symbol
  const parts = pair ? [`1 ${currencyName(pair[1], 1)} in ${currencyName(pair[2])}`, capabilities?.value_kind === 'reference_rate' ? 'Reference rate' : null]
    : asset_class === 'crypto' && currency ? [`${COIN_NAME[base] ?? base} in ${currencyName(currency)}`, place]
    : [asset_class === 'mutual_fund' ? `Scheme ${symbol}` : symbol, place, currency ? currencyName(currency) : null]
  return [...parts, status === 'inactive' ? 'inactive' : null].filter(Boolean).join(' · ')
}
