import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { CompanyLink } from '../components/company/CompanyLink'
import { FIRST_VIEW, groupChildren, layoutChildren } from '../components/company/familyLayout'
import { fail, mockFetch, ok } from '../test/fetchMock'
import type { CompanyChild, CompanyFamily, CompanyRelation, CompanySource, CompanySummary } from '../types/api'
import { CompaniesPage } from './CompaniesPage'

const RELIANCE = '5493003UOETFYRONLG31', SAAVN = '9845003D2F3A1086DA06', DUBAI = '98450001H86WFAE59894'
const company = (lei: string, legal_name: string, over: Partial<CompanySummary> = {}): CompanySummary => ({ lei, legal_name, readable_name: null, country: 'IN', jurisdiction: 'IN', city: 'Mumbai', status: 'ACTIVE', category: 'GENERAL',
  lei_status: 'ISSUED', last_update: '2026-11-02T14:52:35Z', record_url: `https://search.gleif.org/#/record/${lei}`, instrument_id: null, matched_by: null, ...over })
const relation = (child_lei: string, over: Partial<CompanyRelation> = {}): CompanyRelation => ({ child_lei, parent_lei: RELIANCE, type: 'IS_DIRECTLY_CONSOLIDATED_BY', status: 'ACTIVE', period_start: '2024-04-01', period_end: '2025-03-31',
  last_update: '2026-02-10T11:04:09Z', corroboration: 'ENTITY_SUPPLIED_ONLY', documents: 'ACCOUNTS_FILING', record_status: 'PUBLISHED', ...over })
const source: CompanySource = { provider: 'gleif', name: 'GLEIF', url: 'https://www.gleif.org/', licence: 'CC0 1.0', licence_url: 'https://creativecommons.org/publicdomain/zero/1.0/', data_date: '2026-12-24T08:00:00Z', fetched_at: '2026-12-24T09:00:00Z', stale: false, stale_reason: null, limits: ['Ownership percentages are not published by this source.'] }
const reliance = company(RELIANCE, 'RELIANCE INDUSTRIES LIMITED', { instrument_id: 'XNSE:RELIANCE', matched_by: 'name' })
const saavn: CompanyChild = { ...company(SAAVN, 'SAAVN MEDIA LIMITED', { city: 'Ahmedabad' }), relation: relation(SAAVN) }
const dubai: CompanyChild = { ...company(DUBAI, 'ريلاينس إندستريز', { country: 'AE', readable_name: { name: 'RELIANCE INDUSTRIES (MIDDLE EAST) DMCC', kind: 'other_language' } }), relation: relation(DUBAI) }
const missing = { status: 'unavailable', reason: 'not_in_source' } as const
const none = { status: 'exception', reason: 'NON_CONSOLIDATING', company: null, relation: null } as const
const family = (over: Partial<CompanyFamily> = {}): CompanyFamily => ({ company: reliance, parents: { direct: none, ultimate: none }, children: [saavn, dubai], counts: { direct_children: 2, direct_children_returned: 2, ultimate_children: 114, by_country: { IN: 1, AE: 1 } },
  truncated: false, max_children: 300, financials: missing, ownership_percentages: missing, source, ...over })
const child = family({ company: company(SAAVN, 'SAAVN MEDIA LIMITED'), parents: { direct: { status: 'known', reason: null, company: reliance, relation: relation(SAAVN) }, ultimate: { status: 'known', reason: null, company: reliance, relation: relation(SAAVN) } },
  children: [], counts: { direct_children: 0, direct_children_returned: 0, ultimate_children: 0, by_country: {} } })

const open = (url: string, route: Parameters<typeof mockFetch>[0] = (path) => (path.includes('/search') ? ok({ query: 'Reliance Industries', searched_by: 'name', total: 2, source, items: [{ ...reliance, exact: true }, { ...company('335800ZCHXENFPIKUQ19', 'RELIANCE INDUSTRIES LIMITED EMPLOYEES GRATUITY FUND'), exact: false }] })
  : path.includes('/by-instrument/') ? ok({ instrument_id: 'XNSE:RELIANCE', lei: RELIANCE, matched_by: 'name', company: reliance, source }) : path.includes(SAAVN) ? ok(child) : ok(family()))) => {
  window.history.replaceState(null, '', url)
  const fetchMock = mockFetch(route)
  render(<CompaniesPage />)
  return fetchMock
}
const heading = (name: string | RegExp) => screen.findByRole('heading', { level: 1, name })
const list = () => within(screen.getByRole('region', { name: 'List of subsidiaries' }))

afterEach(() => { cleanup(); vi.unstubAllGlobals() })
window.scrollTo = vi.fn() as unknown as typeof window.scrollTo

describe('CompaniesPage', () => {
  it('asks nothing until the visitor searches, then lets them choose among similar names', async () => {
    const fetchMock = open('/companies')
    expect(fetchMock).not.toHaveBeenCalled()
    fireEvent.change(screen.getByLabelText('Company name, ISIN or LEI'), { target: { value: 'Reliance Industries' } })
    fireEvent.click(screen.getByRole('button', { name: 'Search' }))
    const first = await screen.findByRole('link', { name: /^RELIANCE INDUSTRIES LIMITED.*Same name/ })
    expect(window.location.search).toBe('?q=Reliance+Industries')
    expect(screen.getByRole('link', { name: /GRATUITY FUND/ }).textContent).not.toContain('Same name')
    fireEvent.click(first)
    await heading('RELIANCE INDUSTRIES LIMITED')
    expect(window.location.search).toBe(`?lei=${RELIANCE}`)
  })

  it('opens a subsidiary with its own family and goes back by the path', async () => {
    open(`/companies?lei=${RELIANCE}`)
    await heading('RELIANCE INDUSTRIES LIMITED')
    fireEvent.click(list().getByRole('link', { name: /SAAVN MEDIA LIMITED/ }))
    const title = await heading('SAAVN MEDIA LIMITED')
    await waitFor(() => expect(document.activeElement).toBe(title))
    expect(screen.getByText('Its accounts are included in RELIANCE INDUSTRIES LIMITED’s group accounts.')).toBeTruthy()
    expect(screen.getByText('Stated by the company only, not checked against documents')).toBeTruthy()
    expect(screen.getByText('No price data linked')).toBeTruthy()
    expect(screen.getByText('No subsidiaries reported')).toBeTruthy()
    fireEvent.click(within(screen.getByRole('navigation', { name: 'Path' })).getByRole('link', { name: 'RELIANCE INDUSTRIES LIMITED' }))
    await heading('RELIANCE INDUSTRIES LIMITED')
    expect(within(screen.getByRole('navigation', { name: 'Path' })).getAllByRole('listitem')).toHaveLength(2)
  })

  it('says that financials are not available and never shows zero', async () => {
    open(`/companies?lei=${RELIANCE}`)
    await heading('RELIANCE INDUSTRIES LIMITED')
    for (const label of ['Financials', 'Ownership share']) expect(screen.getByText(label).nextElementSibling?.textContent).toBe('Not available from this source')
    expect(screen.getByRole('link', { name: 'Open analysis' }).getAttribute('href')).toBe('/intelligence?id=XNSE%3ARELIANCE')
    expect(screen.getByText(/no parent includes it in group accounts/)).toBeTruthy()
    expect(screen.getByText('Ownership percentages are not published by this source.')).toBeTruthy()
    expect(list().getByText('ريلاينس إندستريز')).toBeTruthy()      // the legal name stays visible beside the readable one
  })

  it('shows the relation of the focused company and moves in the map with the arrow keys', async () => {
    open(`/companies?lei=${RELIANCE}`)
    await heading('RELIANCE INDUSTRIES LIMITED')
    const map = within(screen.getByRole('group', { name: /Map of the companies/ }))
    const [first, second] = map.getAllByRole('link')
    expect([first.getAttribute('tabindex'), second.getAttribute('tabindex')]).toEqual(['0', '-1'])
    first.focus()
    await waitFor(() => expect(document.querySelector('figcaption')!.textContent).toMatch(/Its accounts are included in .* stated by the company only/))
    expect(document.querySelectorAll('.map-links .is-active')).toHaveLength(2)
    fireEvent.keyDown(first, { key: 'ArrowDown' })
    expect(document.activeElement).toBe(second)
  })

  it('explains an error, and marks a stored copy', async () => {
    let down = true
    open(`/companies?lei=${RELIANCE}`, () => (down ? fail(503, 'The company register (GLEIF) cannot be reached right now.', 'PROVIDER_UNAVAILABLE') : ok(family({ source: { ...source, stale: true, stale_reason: 'PROVIDER_UNAVAILABLE' } }))))
    expect((await screen.findByRole('alert')).textContent).toContain('cannot be reached')
    down = false
    fireEvent.click(screen.getByRole('button', { name: /Try again/ }))
    expect(await screen.findByText(/This is the copy stored on/)).toBeTruthy()
  })

  it('finds the company of a share, or says that there is no safe match', async () => {
    open('/companies?instrument=XNSE:RELIANCE')
    await heading('RELIANCE INDUSTRIES LIMITED')
    expect(window.location.search).toBe(`?lei=${RELIANCE}`)
    cleanup()
    open('/companies?instrument=XNSE:OTHER', () => fail(404, 'No company could be matched safely to Other.', 'COMPANY_NOT_FOUND'))
    expect(await screen.findByText(/matched safely to Other/)).toBeTruthy()
  })
})

describe('family with many subsidiaries', () => {
  const many = Array.from({ length: 83 }, (_, i): CompanyChild => ({ ...company(`IN${i}`, `INDIA UNIT ${i}`), relation: null }))
  const children = [...many, dubai, { ...company('GB0', 'LONDON UNIT', { country: 'GB' }), relation: null }]

  it('starts short, keeps small countries, and splits a large one over both sides', () => {
    const groups = groupChildren(children, '', false)
    expect(groups.map((g) => [g.country, g.total])).toEqual([['IN', 83], ['AE', 1], ['GB', 1]].sort((a, b) => Number(b[1]) - Number(a[1])))
    expect(groups.reduce((sum, g) => sum + g.items.length, 0)).toBe(FIRST_VIEW)
    const layout = layoutChildren(groupChildren(children, '', true))
    expect(layout.nodes).toHaveLength(85)
    expect(new Set(layout.nodes.filter((n) => n.child.country === 'IN').map((n) => n.side))).toEqual(new Set(['left', 'right']))
  })

  it('filters by name and shows all on request', async () => {
    open(`/companies?lei=${RELIANCE}`, () => ok(family({ children, counts: { direct_children: 500, direct_children_returned: 85, ultimate_children: null, by_country: {} }, truncated: true })))
    await heading('RELIANCE INDUSTRIES LIMITED')
    expect(screen.getByText(/The register has 500; only 85 are loaded here/)).toBeTruthy()
    const rows = () => document.querySelectorAll('.family-row').length
    expect(rows()).toBe(FIRST_VIEW)
    fireEvent.change(screen.getByLabelText('Filter subsidiaries by name'), { target: { value: 'unit 82' } })
    expect(rows()).toBe(1)
    fireEvent.change(screen.getByLabelText('Filter subsidiaries by name'), { target: { value: '' } })
    fireEvent.click(screen.getAllByRole('button', { name: 'Show all 85' })[0])
    expect(rows()).toBe(85)
  })
})

describe('CompanyLink', () => {
  it('is a plain link for shares only and asks nothing by itself', () => {
    const fetchMock = mockFetch(() => ok({}))
    render(<><CompanyLink instrumentId="XNSE:RELIANCE" /><CompanyLink instrumentId="XNSE:NIFTYBEES" assetClass="etf" /><CompanyLink instrumentId="CRYPTO:BTC-USDT" /><CompanyLink instrumentId="FX:USDINR" /></>)
    expect(screen.getAllByRole('link').map((a) => a.getAttribute('href'))).toEqual(['/companies?instrument=XNSE%3ARELIANCE'])
    expect(fetchMock).not.toHaveBeenCalled()
  })
})
