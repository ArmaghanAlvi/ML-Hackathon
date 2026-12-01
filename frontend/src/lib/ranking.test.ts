// C7 ranking tests driven by shared/ranking_test_vectors.json.
// Owner: Stream D · Roadmap: Stage 5e
import { describe, expect, it } from 'vitest'
import vectors from '@shared/ranking_test_vectors.json'
import {
  bayesianAverage,
  topKLists,
  weightedValue,
  type RankInput,
  type RankOutput,
} from './ranking'

interface VectorCase {
  name: string
  input: { candidates: RankInput[]; weight?: number }
  expected: RankOutput
}

const cases = (vectors as unknown as { cases: VectorCase[] }).cases
const TOLERANCE = 1e-6

describe('C7 ranking test vectors', () => {
  if (cases.length === 0) {
    it('has no shared cases to check yet', () => {
      expect(cases).toEqual([])
    })
  } else {
    for (const c of cases) {
      it(c.name, () => {
        const out = topKLists(c.input.candidates, c.input.weight ?? 0.5)
        expect(Object.keys(out.adjusted_rating).sort()).toEqual(
          Object.keys(c.expected.adjusted_rating).sort(),
        )
        for (const [id, val] of Object.entries(c.expected.adjusted_rating)) {
          expect(Math.abs(out.adjusted_rating[id] - val)).toBeLessThanOrEqual(TOLERANCE)
        }
        expect(out.top_cheapest).toEqual(c.expected.top_cheapest)
        expect(out.top_rated).toEqual(c.expected.top_rated)
        expect([...out.frontier].sort()).toEqual([...c.expected.frontier].sort())
        expect(out.best_value).toEqual(c.expected.best_value)
      })
    }
  }
})

it('loads the ranking test vectors file', () => {
  expect(Array.isArray(cases)).toBe(true)
})

it('uses only rated positive-price items for adjusted ratings and excludes nonpositive prices', () => {
  const candidates: RankInput[] = [
    { id: 'zero-reviews', price: 10, rating: 5, review_count: null },
    { id: 'many-reviews', price: 20, rating: 3, review_count: 10 },
    { id: 'unrated', price: 5, rating: null, review_count: 1000 },
    { id: 'free', price: 0, rating: 1, review_count: 10000 },
    { id: 'negative', price: -1, rating: 5, review_count: 10000 },
  ]
  const adjusted = bayesianAverage(candidates)
  const output = topKLists(candidates)

  expect(adjusted['zero-reviews']).toBe(4)
  expect(Math.abs(adjusted['many-reviews'] - 10 / 3)).toBeLessThanOrEqual(TOLERANCE)
  expect(adjusted).not.toHaveProperty('unrated')
  expect(adjusted).not.toHaveProperty('free')
  expect(adjusted).not.toHaveProperty('negative')
  expect(output.top_cheapest).toEqual(['unrated', 'zero-reviews', 'many-reviews'])
})

it('breaks equal adjusted-rating ties by review count and uses 0.5 for equal normalized values', () => {
  const candidates: RankInput[] = [
    { id: 'few', price: 10, rating: 5, review_count: 0 },
    { id: 'more', price: 10, rating: 5, review_count: 10 },
  ]
  const adjusted = bayesianAverage(candidates)
  const values = weightedValue(candidates, adjusted)

  expect(topKLists(candidates).top_rated).toEqual(['more', 'few'])
  expect(values.few).toBe(0.5)
  expect(values.more).toBe(0.5)
})
