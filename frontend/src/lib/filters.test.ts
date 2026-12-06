import { describe, expect, it } from 'vitest'
import type { Candidate } from '../types/api'
import {
  DEFAULT_CANDIDATE_FILTERS,
  filterAndRankCandidates,
  getSellerOptions,
  hasConditionOptions,
  type CandidateFilters,
} from './filters'

function candidate(overrides: Partial<Candidate> & Pick<Candidate, 'id'>): Candidate {
  return {
    title: overrides.title ?? overrides.id,
    description: null,
    price: 20,
    currency: 'USD',
    rating: 4,
    review_count: 10,
    adjusted_rating: null,
    trust_rating: null,
    source: 'Amazon.com - Seller',
    link: '',
    image_url: '',
    match_label: 'similar',
    match_score: 0.5,
    condition: null,
    reviews_scanned: null,
    top_reviews: [],
    ...overrides,
  }
}

const filters = (overrides: Partial<CandidateFilters> = {}): CandidateFilters => ({
  ...DEFAULT_CANDIDATE_FILTERS,
  ...overrides,
})

describe('candidate filters and ranking', () => {
  it('filters by price, seller, rating, review count, condition, and identical label', () => {
    const candidates = [
      candidate({ id: 'keep', price: 30, source: 'Amazon.com - Seller', rating: 4.5, review_count: 50, condition: 'new', match_label: 'identical' }),
      candidate({ id: 'wrong-seller', source: 'Walmart - Seller', condition: 'new', match_label: 'identical' }),
      candidate({ id: 'low-rating', rating: 3, condition: 'new', match_label: 'identical' }),
      candidate({ id: 'low-reviews', review_count: 2, condition: 'new', match_label: 'identical' }),
      candidate({ id: 'wrong-condition', condition: 'used', match_label: 'identical' }),
      candidate({ id: 'similar', condition: 'new', match_label: 'similar' }),
      candidate({ id: 'too-expensive', price: 80, condition: 'new', match_label: 'identical' }),
    ]

    const result = filterAndRankCandidates(candidates, filters({
      minPrice: 10,
      maxPrice: 40,
      seller: 'Amazon.com - Seller',
      minRating: 4,
      minReviewCount: 10,
      condition: 'new',
      identicalOnly: true,
    }))

    expect(result.candidates.map(({ id }) => id)).toEqual(['keep'])
    expect(result.ranking.top_cheapest).toEqual(['keep'])
  })

  it('groups Amazon marketplace sellers and omits the condition filter when conditions are empty', () => {
    const candidates = [
      candidate({ id: 'amazon-a', source: 'Amazon.com - Seller A' }),
      candidate({ id: 'amazon-b', source: 'Amazon.com - Seller B' }),
      candidate({ id: 'walmart', source: 'Walmart - Seller' }),
    ]

    expect(getSellerOptions(candidates)).toContainEqual({
      group: 'Amazon',
      label: 'Seller A',
      value: 'Amazon.com - Seller A',
    })
    expect(hasConditionOptions(candidates)).toBe(false)
    expect(hasConditionOptions([candidate({ id: 'new', condition: 'new' })])).toBe(true)
  })

  it('sorts by price, filtered-set adjusted rating, or match score with missing values last', () => {
    const candidates = [
      candidate({ id: 'low', price: 10, rating: 3, review_count: 0, match_score: 0.2 }),
      candidate({ id: 'high', price: 30, rating: 5, review_count: 100, match_score: 0.9 }),
      candidate({ id: 'unpriced', price: null, match_score: null }),
    ]

    expect(filterAndRankCandidates(candidates, filters({ sortBy: 'price' })).candidates.map(({ id }) => id))
      .toEqual(['low', 'high', 'unpriced'])
    expect(filterAndRankCandidates(candidates, filters({ sortBy: 'adjusted_rating' })).candidates.map(({ id }) => id))
      .toEqual(['high', 'low', 'unpriced'])
    expect(filterAndRankCandidates(candidates, filters({ sortBy: 'match_score' })).candidates.map(({ id }) => id))
      .toEqual(['high', 'low', 'unpriced'])
  })

  it('recomputes ranking lists from the filtered candidate set', () => {
    const candidates = [
      candidate({ id: 'amazon', price: 10, source: 'Amazon.com - Seller' }),
      candidate({ id: 'walmart', price: 5, source: 'Walmart - Seller' }),
    ]

    const result = filterAndRankCandidates(candidates, filters({ seller: 'Amazon.com - Seller' }))

    expect(result.ranking.top_cheapest).toEqual(['amazon'])
    expect(result.ranking.adjusted_rating).toEqual({ amazon: 4 })
  })

  it('uses the text-mode USD pool when match labels are null', () => {
    const textCandidate = candidate({ id: 'text-result', match_label: null, match_score: null })

    expect(filterAndRankCandidates([textCandidate], filters()).ranking.top_cheapest)
      .toEqual(['text-result'])
  })

  it('does not drop null-labeled candidates when identical-only state is active', () => {
    const textCandidate = candidate({ id: 'text-result', match_label: null, match_score: null })

    expect(filterAndRankCandidates([textCandidate], filters({ identicalOnly: true })).candidates)
      .toEqual([textCandidate])
  })
})