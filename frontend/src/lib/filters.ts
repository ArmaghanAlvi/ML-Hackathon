import type { Candidate, Condition } from '../types/api'
import { topKLists, type RankInput, type RankOutput } from './ranking'

export type CandidateSort = 'price' | 'adjusted_rating' | 'match_score' | 'review_count'
export type ConditionFilterValue = Condition | 'not_stated'

export interface CandidateFilters {
  sellers: string[]
  minPrice: number | null
  maxPrice: number | null
  minRating: number | null
  maxRating: number | null
  minReviewCount: number | null
  maxReviewCount: number | null
  condition: ConditionFilterValue[]
  identicalOnly: boolean
  sortBy: CandidateSort
}

export interface SellerOption {
  label: string
  key: string
  count: number
}

export interface NumericBounds {
  min: number
  max: number
}

export interface CandidateFilterBounds {
  price: NumericBounds
  rating: NumericBounds
  reviewCount: NumericBounds
}

export type NumericFilterKey =
  | 'minPrice'
  | 'maxPrice'
  | 'minRating'
  | 'maxRating'
  | 'minReviewCount'
  | 'maxReviewCount'

export interface NumericInputValidation {
  value: number | null
  displayValue: string
  error: string | null
  hadError: boolean
}

export interface FilteredCandidates {
  candidates: Candidate[]
  ranking: RankOutput
}

export const DEFAULT_CANDIDATE_FILTERS: CandidateFilters = {
  sellers: [],
  minPrice: null,
  maxPrice: null,
  minRating: null,
  maxRating: null,
  minReviewCount: null,
  maxReviewCount: null,
  condition: ['new', 'used', 'refurbished', 'not_stated'],
  identicalOnly: false,
  sortBy: 'price',
}

export function normalizeSellerName(source: string): string {
  const name = source
    .trim()
    .replace(/\s+-\s+seller\s*$/i, '')
    .replace(/\.com$/i, '')
    .trim()
  return name || 'Store unavailable'
}

export function sellerKey(source: string): string {
  return normalizeSellerName(source).toLocaleLowerCase('en-US')
}

export function getSellerOptions(candidates: Candidate[]): SellerOption[] {
  const options = new Map<string, SellerOption>()
  for (const candidate of candidates) {
    const label = normalizeSellerName(candidate.source)
    const key = label.toLocaleLowerCase('en-US')
    const existing = options.get(key)
    if (existing) existing.count += 1
    else options.set(key, { key, label, count: 1 })
  }

  return [...options.values()].sort(
    (left, right) => left.label.localeCompare(right.label, undefined, { sensitivity: 'base' }),
  )
}

function finiteValues(values: Array<number | null | undefined>): number[] {
  return values.filter((value): value is number => value != null && Number.isFinite(value))
}

function observedBounds(
  values: Array<number | null | undefined>,
  fallback: NumericBounds,
  minimum: number,
  maximum: number,
  round = false,
): NumericBounds {
  const observed = finiteValues(values).map((value) => round ? Math.round(value) : value)
  if (observed.length === 0) return fallback

  const min = Math.min(...observed)
  const max = Math.max(...observed)
  return {
    min: Math.min(maximum, Math.max(minimum, min)),
    max: Math.max(
      Math.min(maximum, Math.max(minimum, min)),
      Math.min(maximum, Math.max(minimum, max)),
    ),
  }
}

export function getCandidateFilterBounds(candidates: Candidate[]): CandidateFilterBounds {
  return {
    price: observedBounds(candidates.map((candidate) => candidate.price), { min: 0, max: 0 }, 0, Infinity),
    rating: observedBounds(candidates.map((candidate) => candidate.rating), { min: 0, max: 5 }, 0, 5),
    reviewCount: observedBounds(
      candidates.map((candidate) => candidate.review_count),
      { min: 0, max: 0 },
      0,
      Infinity,
      true,
    ),
  }
}

function numericKind(field: NumericFilterKey): keyof CandidateFilterBounds {
  if (field.endsWith('Price')) return 'price'
  if (field.endsWith('Rating')) return 'rating'
  return 'reviewCount'
}

export function formatNumericBound(value: number, kind: keyof CandidateFilterBounds): string {
  if (kind === 'price') {
    return new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' }).format(value)
  }
  return kind === 'reviewCount' ? Math.round(value).toLocaleString('en-US') : String(value)
}

function allowedRangeMessage(bounds: NumericBounds, kind: keyof CandidateFilterBounds): string {
  const unit = kind === 'reviewCount' ? ' reviews' : ''
  return `Allowed range: ${formatNumericBound(bounds.min, kind)} to ${formatNumericBound(bounds.max, kind)}${unit}.`
}

export function validateNumericFilterInput(
  rawValue: string,
  field: NumericFilterKey,
  bounds: NumericBounds,
  otherValue: number | null,
  hadError = false,
): NumericInputValidation {
  const isMinimum = field.startsWith('min')
  const kind = numericKind(field)
  const boundValue = isMinimum ? bounds.min : bounds.max
  const rangeError = allowedRangeMessage(bounds, kind)
  const trimmedValue = rawValue.trim()

  if (!trimmedValue && !hadError) {
    return { value: boundValue, displayValue: '', error: null, hadError: false }
  }

  if (!trimmedValue) {
    return { value: boundValue, displayValue: String(boundValue), error: rangeError, hadError: true }
  }

  const parsedValue = Number(trimmedValue)
  if (!Number.isFinite(parsedValue)) {
    return { value: boundValue, displayValue: String(boundValue), error: rangeError, hadError: true }
  }

  const isReviewCount = kind === 'reviewCount'
  let value = isReviewCount ? Math.round(parsedValue) : parsedValue
  let invalid = parsedValue < bounds.min || parsedValue > bounds.max
  value = Math.min(bounds.max, Math.max(bounds.min, value))

  const otherBound = otherValue ?? (isMinimum ? bounds.max : bounds.min)
  if ((isMinimum && value > otherBound) || (!isMinimum && value < otherBound)) {
    value = otherBound
    invalid = true
  }

  return {
    value,
    displayValue: String(value),
    error: invalid ? rangeError : null,
    hadError: invalid,
  }
}

export function hasConditionOptions(candidates: Candidate[]): boolean {
  return candidates.some(
    (candidate) => candidate.condition != null && (candidate.condition as string) !== '',
  )
}

export function getConditionOptions(candidates: Candidate[]): ConditionFilterValue[] {
  const conditions: Condition[] = ['new', 'used', 'refurbished']
  const options: ConditionFilterValue[] = conditions.filter((condition) =>
    candidates.some((candidate) => candidate.condition === condition),
  )
  if (candidates.some((candidate) => !candidate.condition)) options.push('not_stated')
  return options
}

function rankInputs(candidates: Candidate[]): RankInput[] {
  return candidates.flatMap((candidate) => {
    if (
      (candidate.match_label != null &&
        candidate.match_label !== 'identical' &&
        candidate.match_label !== 'similar') ||
      candidate.currency !== 'USD' ||
      candidate.price == null
    ) {
      return []
    }

    return [{
      id: candidate.id,
      price: candidate.price,
      rating: candidate.rating ?? null,
      review_count: candidate.review_count ?? null,
    }]
  })
}

function compareNullable(
  left: number | null | undefined,
  right: number | null | undefined,
  descending: boolean,
): number {
  if (left == null) return right == null ? 0 : 1
  if (right == null) return -1
  return descending ? right - left : left - right
}

export function filterAndRankCandidates(
  candidates: Candidate[],
  filters: CandidateFilters,
  weight = 0.5,
): FilteredCandidates {
  const bounds = getCandidateFilterBounds(candidates)
  const filtered = candidates.filter((candidate) =>
    (filters.minPrice == null || filters.minPrice === bounds.price.min ||
      (candidate.price != null && candidate.price >= filters.minPrice)) &&
    (filters.maxPrice == null || filters.maxPrice === bounds.price.max ||
      (candidate.price != null && candidate.price <= filters.maxPrice)) &&
    (filters.sellers.length === 0 || filters.sellers.includes(sellerKey(candidate.source))) &&
    (filters.minRating == null || filters.minRating === bounds.rating.min ||
      (candidate.rating != null && candidate.rating >= filters.minRating)) &&
    (filters.maxRating == null || filters.maxRating === bounds.rating.max ||
      (candidate.rating != null && candidate.rating <= filters.maxRating)) &&
    (filters.minReviewCount == null || filters.minReviewCount === bounds.reviewCount.min ||
      (candidate.review_count != null && candidate.review_count >= filters.minReviewCount)) &&
    (filters.maxReviewCount == null || filters.maxReviewCount === bounds.reviewCount.max ||
      (candidate.review_count != null && candidate.review_count <= filters.maxReviewCount)) &&
    filters.condition.includes(candidate.condition || 'not_stated') &&
    (!filters.identicalOnly || candidate.match_label == null || candidate.match_label === 'identical'),
  )

  const ranking = topKLists(rankInputs(filtered), weight)
  const originalOrder = new Map(filtered.map((candidate, index) => [candidate.id, index]))
  const labelOrder = { identical: 0, similar: 1, none: 2 } as const
  const sorted = filtered.slice().sort((left, right) => {
    if (left.match_label != null && right.match_label != null) {
      const labelComparison = labelOrder[left.match_label] - labelOrder[right.match_label]
      if (labelComparison !== 0) return labelComparison
    }

    let order = 0
    if (filters.sortBy === 'price') {
      order = compareNullable(left.price, right.price, false)
    } else if (filters.sortBy === 'adjusted_rating') {
      order = compareNullable(
        ranking.adjusted_rating[left.id],
        ranking.adjusted_rating[right.id],
        true,
      )
    } else if (filters.sortBy === 'review_count') {
      order = compareNullable(left.review_count, right.review_count, true)
    } else {
      order = compareNullable(left.match_score, right.match_score, true)
    }
    return order || originalOrder.get(left.id)! - originalOrder.get(right.id)!
  })

  return { candidates: sorted, ranking }
}