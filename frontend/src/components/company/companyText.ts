// Plain words for the codes of the GLEIF register. Unknown codes are shown as "not stated", never guessed.
import type { CompanyParent, CompanyRelation, CompanySummary } from '../../types/api'
import { fmtDate } from '../../utils/format'

export const NOT_IN_SOURCE = 'Not available from this source'

/** The name people can read here: the English or transliterated one when the legal name is in another script. */
export const displayName = (company: CompanySummary) => company.readable_name?.name ?? company.legal_name

const regions = typeof Intl.DisplayNames === 'function' ? new Intl.DisplayNames(undefined, { type: 'region' }) : null
export function countryName(code: string | null) {
  if (!code) return 'Country not stated'
  try { return regions?.of(code) ?? code } catch { return code }
}

const day = (stamp: string | null | undefined) => stamp?.slice(0, 10) ?? null
export const fmtDay = (stamp: string | null | undefined) => (day(stamp) ? fmtDate(day(stamp)) : 'not stated')
export const periodText = (relation: CompanyRelation) => (relation.period_start || relation.period_end ? `${fmtDay(relation.period_start)} to ${fmtDay(relation.period_end)}` : 'not stated')

const CONFIRMED: Record<string, [string, string]> = {
  FULLY_CORROBORATED: ['Checked by the LEI issuer against public documents', 'checked against documents'],
  PARTIALLY_CORROBORATED: ['Partly checked by the LEI issuer', 'partly checked'],
  ENTITY_SUPPLIED_ONLY: ['Stated by the company only, not checked against documents', 'stated by the company only'],
}
export const confirmedBy = (relation: CompanyRelation) => CONFIRMED[relation.corroboration ?? '']?.[0] ?? 'not stated'
export const confirmedShort = (relation: CompanyRelation) => CONFIRMED[relation.corroboration ?? '']?.[1] ?? 'confirmation not stated'

export const possessive = (name: string) => (/s$/i.test(name) ? `${name}’` : `${name}’s`)

/** "Its accounts are included in Reliance Industries' group accounts." */
export function relationSentence(relation: CompanyRelation, parentName: string) {
  const owner = possessive(parentName)
  const ended = relation.status && relation.status !== 'ACTIVE' ? ' This relation is reported as ended.' : ''
  if (relation.type === 'IS_DIRECTLY_CONSOLIDATED_BY') return `Its accounts are included in ${owner} group accounts.${ended}`
  if (relation.type === 'IS_ULTIMATELY_CONSOLIDATED_BY') return `Its accounts are included in ${owner} group accounts at the top of the group.${ended}`
  return `It reports a relation to ${parentName}.${ended}`
}

const EXCEPTION: Record<string, string> = {
  NON_CONSOLIDATING: 'the company says that no parent includes it in group accounts',
  NO_KNOWN_PERSON: 'the company says that no single owner controls it',
  NATURAL_PERSONS: 'the company reports that people, not a parent company, stand above it',
  NO_LEI: 'its parent has no LEI, so it cannot be shown here',
  NON_PUBLIC: 'the company says that it may not publish its parent',
}
export function noParentText(parent: CompanyParent) {
  if (parent.status === 'exception') return `None shown: ${EXCEPTION[parent.reason ?? ''] ?? 'the company gave a reason for not reporting one'}.`
  return 'Not reported to this source. It may still have a parent.'
}

export const statusText = (company: CompanySummary) => (company.status === 'ACTIVE' ? 'Active company' : company.status === 'INACTIVE' ? 'No longer active' : 'Status not stated')
export const companyHref = (lei: string) => `/companies?lei=${encodeURIComponent(lei)}`
export const analysisHref = (instrumentId: string) => `/intelligence?id=${encodeURIComponent(instrumentId)}`
