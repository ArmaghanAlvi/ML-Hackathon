import { describe, expect, it } from 'vitest'
import type { Candidate } from '../types/api'
import { searchCandidates } from './search'

function candidate(overrides: Partial<Candidate> & Pick<Candidate, 'id' | 'title'>): Candidate {
  return {
    description: null,
    price: 10,
    currency: 'USD',
    rating: 4,
    review_count: 10,
    adjusted_rating: 4,
    trust_rating: null,
    source: 'Seller',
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

describe('item search', () => {
  it('ignores punctuation, requires every query term, and prioritizes title matches', () => {
    const candidates = [
      candidate({ id: 'seller', title: 'Desk lamp', source: 'Blue Sky Lighting' }),
      candidate({ id: 'title', title: 'Blue-Sky desk lamp' }),
      candidate({ id: 'partial', title: 'Blue sky light' }),
    ]

    expect(searchCandidates(candidates, 'blue-sky, lamp!', 'price').map(({ id }) => id))
      .toEqual(['title', 'seller'])
  })

  it('keeps the most relevant fifty before applying the selected sort', () => {
    const candidates = Array.from({ length: 60 }, (_, index) =>
      candidate({ id: `result-${index}`, title: `Blue lamp ${index}`, price: 60 - index }),
    )

    const results = searchCandidates(candidates, 'blue lamp', 'price')

    expect(results).toHaveLength(50)
    expect(results[0].id).toBe('result-49')
    expect(results.at(-1)?.id).toBe('result-0')
  })

  it('preserves match-label grouping and selected sort within labels', () => {
    const candidates = [
      candidate({ id: 'similar-cheap', title: 'blue lamp', price: 1, match_label: 'similar' }),
      candidate({ id: 'identical-high', title: 'blue lamp', price: 20, match_label: 'identical' }),
      candidate({ id: 'identical-low', title: 'blue lamp', price: 10, match_label: 'identical' }),
      candidate({ id: 'none', title: 'blue lamp', price: 0, match_label: 'none' }),
    ]

    expect(searchCandidates(candidates, 'blue lamp', 'price').map(({ id }) => id))
      .toEqual(['identical-low', 'identical-high', 'similar-cheap', 'none'])
  })

  it('leaves the ordered candidate list unchanged for blank search text', () => {
    const candidates = [candidate({ id: 'a', title: 'A' }), candidate({ id: 'b', title: 'B' })]
    expect(searchCandidates(candidates, '  ', 'price')).toBe(candidates)
  })

  it('matches the start of a word, so a partial word is enough', () => {
    const candidates = [
      candidate({ id: 'hydroflask', title: 'HydroFlask 32 oz Wide Mouth' }),
      candidate({ id: 'other', title: 'Stanley Quencher tumbler' }),
    ]
    expect(searchCandidates(candidates, 'hydro', 'price').map(({ id }) => id)).toEqual(['hydroflask'])
    expect(searchCandidates(candidates, 'HYD wide', 'price').map(({ id }) => id)).toEqual(['hydroflask'])
  })

  it('matches inside a word and across words written together, for terms of 3+ characters', () => {
    const candidates = [
      candidate({ id: 'joined', title: 'HydroFlask bottle' }),
      candidate({ id: 'split', title: 'Hydro Flask bottle' }),
      candidate({ id: 'other', title: 'Glass jar' }),
    ]
    expect(searchCandidates(candidates, 'flask', 'price').map(({ id }) => id)).toEqual(['split', 'joined'])
    expect(searchCandidates(candidates, 'hydroflask', 'price').map(({ id }) => id)).toEqual(['joined', 'split'])
    // Two-letter fragments only match at the start of a word: "as" is not the start of any word here.
    expect(searchCandidates(candidates, 'as', 'price')).toEqual([])
  })

  it('ranks whole-word matches above partial ones', () => {
    const candidates = [
      candidate({ id: 'prefix', title: 'Lampshade cover' }),
      candidate({ id: 'exact', title: 'Desk lamp' }),
    ]
    // Same label and price, so relevance decides the order.
    expect(searchCandidates(candidates, 'lamp', 'price').map(({ id }) => id)).toEqual(['exact', 'prefix'])
  })
})
