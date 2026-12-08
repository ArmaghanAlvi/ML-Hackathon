import { describe, expect, it } from 'vitest'
import type { Candidate } from '../types/api'
import {
  DEFAULT_CANDIDATE_FILTERS,
  filterAndRankCandidates,
  getCandidateFilterBounds,
  getConditionOptions,
  getSellerOptions,
  hasConditionOptions,
  sellerKey,
  validateNumericFilterInput,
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
  condition: ['new', 'used', 'refurbished', 'not_stated'],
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
      sellers: [sellerKey('Amazon.com - Seller')],
      minRating: 4,
      minReviewCount: 10,
      condition: ['new'],
      identicalOnly: true,
    }))

    expect(result.candidates.map(({ id }) => id)).toEqual(['keep'])
    expect(result.ranking.top_cheapest).toEqual(['keep'])
  })

  it('normalizes and deduplicates seller names with case-insensitive product counts', () => {
    const candidates = [
      candidate({ id: 'amazon-a', source: 'Amazon.com - Seller' }),
      candidate({ id: 'amazon-b', source: 'amazon' }),
      candidate({ id: 'amazon-c', source: 'AMAZON.COM - SELLER' }),
      candidate({ id: 'walmart', source: 'Walmart - Seller' }),
    ]

    expect(getSellerOptions(candidates)).toContainEqual({ key: 'amazon', label: 'Amazon', count: 3 })
    expect(getSellerOptions(candidates).filter(({ key }) => key === 'amazon')).toHaveLength(1)
    expect(hasConditionOptions(candidates)).toBe(false)
    expect(hasConditionOptions([candidate({ id: 'new', condition: 'new' })])).toBe(true)
  })

  it('sorts by price, adjusted rating, match score, or review count with missing values last', () => {
    const candidates = [
      candidate({ id: 'low', price: 10, rating: 3, review_count: 0, match_score: 0.2 }),
      candidate({ id: 'high', price: 30, rating: 5, review_count: 100, match_score: 0.9 }),
      candidate({ id: 'unpriced', price: null, review_count: null, match_score: null }),
      candidate({ id: 'no-reviews', price: 25, review_count: null, match_score: 0.8 }),
    ]

    expect(filterAndRankCandidates(candidates, filters({ sortBy: 'price' })).candidates.map(({ id }) => id))
      .toEqual(['low', 'no-reviews', 'high', 'unpriced'])
    expect(filterAndRankCandidates(candidates, filters({ sortBy: 'adjusted_rating' })).candidates.map(({ id }) => id))
      .toEqual(['high', 'low', 'no-reviews', 'unpriced'])
    expect(filterAndRankCandidates(candidates, filters({ sortBy: 'match_score' })).candidates.map(({ id }) => id))
      .toEqual(['high', 'no-reviews', 'low', 'unpriced'])
    expect(filterAndRankCandidates(candidates, filters({ sortBy: 'review_count' })).candidates.map(({ id }) => id))
      .toEqual(['high', 'low', 'unpriced', 'no-reviews'])
  })

  it('orders image matches before similar products and other results, sorting within each label', () => {
    const candidates = [
      candidate({ id: 'similar-expensive', price: 40, match_label: 'similar' }),
      candidate({ id: 'none-cheap', price: 1, match_label: 'none' }),
      candidate({ id: 'identical-expensive', price: 90, match_label: 'identical' }),
      candidate({ id: 'similar-cheap', price: 10, match_label: 'similar' }),
      candidate({ id: 'identical-cheap', price: 5, match_label: 'identical' }),
      candidate({ id: 'none-expensive', price: 50, match_label: 'none' }),
    ]

    expect(filterAndRankCandidates(candidates, filters({ sortBy: 'price' })).candidates.map(({ id }) => id))
      .toEqual([
        'identical-cheap',
        'identical-expensive',
        'similar-cheap',
        'similar-expensive',
        'none-cheap',
        'none-expensive',
      ])
  })

  it('keeps the existing selected sort for null-labeled text-mode candidates', () => {
    const candidates = [
      candidate({ id: 'more-expensive', price: 40, match_label: null, match_score: null }),
      candidate({ id: 'less-expensive', price: 10, match_label: null, match_score: null }),
    ]

    expect(filterAndRankCandidates(candidates, filters({ sortBy: 'price' })).candidates.map(({ id }) => id))
      .toEqual(['less-expensive', 'more-expensive'])
  })

  it('recomputes ranking lists from the filtered candidate set', () => {
    const candidates = [
      candidate({ id: 'amazon', price: 10, source: 'Amazon.com - Seller' }),
      candidate({ id: 'walmart', price: 5, source: 'Walmart - Seller' }),
    ]

    const result = filterAndRankCandidates(
      candidates,
      filters({ sellers: [sellerKey('Amazon.com - Seller')] }),
    )

    expect(result.ranking.top_cheapest).toEqual(['amazon'])
    expect(result.ranking.adjusted_rating).toEqual({ amazon: 4 })
  })

  it('uses the supplied best-value weight when reranking filtered candidates', () => {
    const candidates = [
      candidate({ id: 'cheaper', price: 10, rating: 3, review_count: 10 }),
      candidate({ id: 'higher-rated', price: 20, rating: 5, review_count: 10 }),
    ]

    const priceWeighted = filterAndRankCandidates(candidates, filters(), 0)
    const ratingWeighted = filterAndRankCandidates(candidates, filters(), 1)

    expect(priceWeighted.ranking.best_value[0]).toBe('cheaper')
    expect(ratingWeighted.ranking.best_value[0]).toBe('higher-rated')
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

  it('filters by multiple selected sellers and treats no selection as all sellers', () => {
    const candidates = [
      candidate({ id: 'amazon', source: 'Amazon.com - Seller' }),
      candidate({ id: 'walmart', source: 'Walmart' }),
      candidate({ id: 'target', source: 'Target' }),
    ]

    expect(filterAndRankCandidates(candidates, filters({
      sellers: [sellerKey('Amazon'), sellerKey('Walmart')],
    })).candidates.map(({ id }) => id)).toEqual(['amazon', 'walmart'])
    expect(filterAndRankCandidates(candidates, filters({ sellers: [] })).candidates).toHaveLength(3)
  })

  it('builds present and not-stated condition options and filters to the checked set', () => {
    const candidates = [
      candidate({ id: 'new', condition: 'new' }),
      candidate({ id: 'used', condition: 'used' }),
      candidate({ id: 'not-stated', condition: null }),
    ]

    expect(getConditionOptions(candidates)).toEqual(['new', 'used', 'not_stated'])
    expect(filterAndRankCandidates(candidates, filters({ condition: ['new', 'not_stated'] }))
      .candidates.map(({ id }) => id)).toEqual(['new', 'not-stated'])
    expect(filterAndRankCandidates(candidates, filters({ condition: [] })).candidates).toEqual([])
  })

  it('computes numeric bounds from candidates and constrains ratings to zero through five', () => {
    const bounds = getCandidateFilterBounds([
      candidate({ id: 'one', price: 4.5, rating: -1, review_count: 7 }),
      candidate({ id: 'two', price: 129.99, rating: 6, review_count: 80 }),
    ])

    expect(bounds).toEqual({
      price: { min: 4.5, max: 129.99 },
      rating: { min: 0, max: 5 },
      reviewCount: { min: 7, max: 80 },
    })
  })

  it('leaves a normal empty field unfiltered and validates empty-after-error to its field bound', () => {
    expect(validateNumericFilterInput('', 'minPrice', { min: 4.5, max: 129.99 }, null)).toEqual({
      value: 4.5,
      displayValue: '',
      error: null,
      hadError: false,
    })
    const correctedMin = validateNumericFilterInput(
      '', 'minPrice', { min: 4.5, max: 129.99 }, null, true,
    )
    const correctedMax = validateNumericFilterInput(
      '', 'maxPrice', { min: 4.5, max: 129.99 }, null, true,
    )

    expect(correctedMin.value).toBe(4.5)
    expect(correctedMax.value).toBe(129.99)
    expect(correctedMin.error).toContain('$4.50 to $129.99')
    expect(correctedMax.error).toContain('$4.50 to $129.99')
  })

  it('treats bounds as no-op filters, preserving candidates with missing values', () => {
    const candidates = [
      candidate({ id: 'priced', price: 4.5 }),
      candidate({ id: 'missing-price', price: null }),
    ]

    expect(filterAndRankCandidates(candidates, filters({ minPrice: 4.5, maxPrice: 4.5 }))
      .candidates.map(({ id }) => id)).toEqual(['priced', 'missing-price'])
  })

  it('clamps nonnumeric, negative, and out-of-range values and names the allowed range', () => {
    const bounds = { min: 4.5, max: 129.99 }

    for (const [rawValue, field, expected] of [
      ['not a number', 'minPrice', 4.5],
      ['-1', 'minPrice', 4.5],
      ['200', 'maxPrice', 129.99],
    ] as const) {
      const result = validateNumericFilterInput(rawValue, field, bounds, null)
      expect(result.value).toBe(expected)
      expect(result.error).toContain('$4.50 to $129.99')
      expect(result.hadError).toBe(true)
    }
  })

  it('corrects crossed minimum and maximum values to the other field', () => {
    const bounds = { min: 0, max: 10 }

    expect(validateNumericFilterInput('8', 'minRating', bounds, 5).value).toBe(5)
    expect(validateNumericFilterInput('3', 'maxRating', bounds, 5).value).toBe(5)
    expect(validateNumericFilterInput('8', 'minRating', bounds, 5).error).toContain('0 to 10')
  })

  it('rounds decimal review counts to the nearest whole number', () => {
    const result = validateNumericFilterInput('7.6', 'minReviewCount', { min: 0, max: 10 }, null)

    expect(result.value).toBe(8)
    expect(result.displayValue).toBe('8')
    expect(result.error).toBeNull()
  })
})