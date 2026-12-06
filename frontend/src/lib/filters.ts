import type { Candidate, Condition } from '../types/api'
import { topKLists, type RankInput, type RankOutput } from './ranking'

export type CandidateSort = 'price' | 'adjusted_rating' | 'match_score'

export interface CandidateFilters {
  minPrice: number | null
  maxPrice: number | null
  seller: string | null
  minRating: number | null
  minReviewCount: number | null
  condition: Condition | null
  identicalOnly: boolean
  sortBy: CandidateSort
}

export interface SellerOption {
  group: string
  label: string
  value: string
}

export interface FilteredCandidates {
  candidates: Candidate[]
  ranking: RankOutput
}

export const DEFAULT_CANDIDATE_FILTERS: CandidateFilters = {
  minPrice: null,
  maxPrice: null,
  seller: null,
  minRating: null,
  minReviewCount: null,
  condition: null,
  identicalOnly: false,
  sortBy: 'price',
}

function sellerParts(source: string): { group: string; label: string } {
  const [marketplace, ...sellerParts] = source.split(' - ')
  const group = marketplace.replace(/\.com$/i, '')
  return {
    group,
    label: sellerParts.length > 0 ? sellerParts.join(' - ') : source,
  }
}

export function getSellerOptions(candidates: Candidate[]): SellerOption[] {
  const options = candidates.map((candidate) => {
    const parts = sellerParts(candidate.source)
    return { ...parts, value: candidate.source }
  })

  return [...new Map(options.map((option) => [option.value, option])).values()].sort(
    (left, right) => left.group.localeCompare(right.group) || left.label.localeCompare(right.label),
  )
}

export function hasConditionOptions(candidates: Candidate[]): boolean {
  return candidates.some(
    (candidate) => candidate.condition != null && (candidate.condition as string) !== '',
  )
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
): FilteredCandidates {
  const filtered = candidates.filter((candidate) =>
    (filters.minPrice == null || (candidate.price != null && candidate.price >= filters.minPrice)) &&
    (filters.maxPrice == null || (candidate.price != null && candidate.price <= filters.maxPrice)) &&
    (filters.seller == null || candidate.source === filters.seller) &&
    (filters.minRating == null || (candidate.rating != null && candidate.rating >= filters.minRating)) &&
    (filters.minReviewCount == null ||
      (candidate.review_count != null && candidate.review_count >= filters.minReviewCount)) &&
    (filters.condition == null || candidate.condition === filters.condition) &&
    (!filters.identicalOnly || candidate.match_label == null || candidate.match_label === 'identical'),
  )

  const ranking = topKLists(rankInputs(filtered))
  const originalOrder = new Map(filtered.map((candidate, index) => [candidate.id, index]))
  const sorted = filtered.slice().sort((left, right) => {
    let order = 0
    if (filters.sortBy === 'price') {
      order = compareNullable(left.price, right.price, false)
    } else if (filters.sortBy === 'adjusted_rating') {
      order = compareNullable(
        ranking.adjusted_rating[left.id],
        ranking.adjusted_rating[right.id],
        true,
      )
    } else {
      order = compareNullable(left.match_score, right.match_score, true)
    }
    return order || originalOrder.get(left.id)! - originalOrder.get(right.id)!
  })

  return { candidates: sorted, ranking }
}