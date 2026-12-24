// Where an instrument is listed, read from its Aventra id (ml/instruments/ids.py): CRYPTO:BTC-USDT is Binance, CRYPTO:CB-BTC-USD is Coinbase, CRYPTO:CG-bitcoin is CoinGecko.
export interface Listing { venue: string; base: string }

/** Venue and base asset of a crypto pair; null for every other instrument, whose id is unique to one listing. */
export function cryptoListing(instrumentId: string): Listing | null {
  if (!instrumentId.startsWith('CRYPTO:')) return null
  const code = instrumentId.slice('CRYPTO:'.length)
  if (code.startsWith('CG-')) return { venue: 'CoinGecko', base: code.slice(3).toUpperCase() }
  const coinbase = code.startsWith('CB-'), pair = coinbase ? code.slice(3) : code
  return { venue: coinbase ? 'Coinbase' : 'Binance', base: pair.slice(0, pair.lastIndexOf('-')) || pair }
}
