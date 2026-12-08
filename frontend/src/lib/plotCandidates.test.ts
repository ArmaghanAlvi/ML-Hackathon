import { describe, expect, it } from 'vitest'
import { isPlottable, plotPoints, topPlotCandidates } from './plotCandidates'
import { bayesianAverage } from './ranking'
import type { Candidate } from '../types/api'

function point(id: string, match_score: number | null) {
  return { id, candidate: { match_score } }
}

describe('scatter point limit', () => {
  it('keeps the highest match scores and puts null scores last', () => {
    const points = [point('low', 0.2), point('missing', null), point('high', 0.95), point('mid', 0.6)]
    expect(topPlotCandidates(points).map(({ id }) => id)).toEqual(['high', 'mid', 'low', 'missing'])
  })

  it('keeps response order for text mode when every score is null', () => {
    const points = [point('first', null), point('second', null), point('third', null)]
    expect(topPlotCandidates(points, 2).map(({ id }) => id)).toEqual(['first', 'second'])
  })

  it('keeps the fifty highest-scoring points when the plotted set is larger', () => {
    const points = Array.from({ length: 60 }, (_, index) => point(`point-${index}`, index / 60))
    const visible = topPlotCandidates(points)

    expect(visible).toHaveLength(50)
    expect(visible[0].id).toBe('point-59')
    expect(visible.at(-1)?.id).toBe('point-10')
  })

  it('does not drop any points when there are fewer than the limit', () => {
    const points = [point('first', 0.2), point('second', 0.4)]
    expect(topPlotCandidates(points)).toEqual([points[1], points[0]])
  })
})

type Label = 'identical' | 'similar' | 'none' | null

function item(id: string, label: Label, price: number | null, rating: number | null, reviews: number | null, currency = 'USD') {
  return { id, match_label: label, price, rating, review_count: reviews, currency }
}

describe('plot points (every product with a USD price and a rating)', () => {
  const items = [
    item('a', 'identical', 20, 4.5, 100),
    item('b', 'similar', 10, 4.0, 10),
    item('c', 'identical', 30, 5.0, 1000),
    item('other', 'none', 15, 3.0, 50),
    item('noPrice', 'identical', null, 4.8, 10),
    item('noRating', 'similar', 12, null, 5),
    item('zero', 'identical', 0, 4.1, 5),
    item('euro', 'identical', 25, 4.2, 5, 'EUR'),
  ]

  it('plots "Other results" too, and skips only items without a USD price > 0 and a rating', () => {
    expect(plotPoints(items).map(({ candidate }) => candidate.id)).toEqual(['a', 'b', 'c', 'other'])
    expect(isPlottable(item('x', 'none', 5, 4, null))).toBe(true)
  })

  it('gives pool products exactly the C7 adjusted rating, and marks other results as outside the pool', () => {
    const points = plotPoints(items)
    const c7 = bayesianAverage(items.slice(0, 3).map(({ id, price, rating, review_count }) => ({
      id, price: price!, rating, review_count,
    })))
    for (const point of points.filter(({ inPool }) => inPool)) {
      expect(point.adjustedRating).toBeCloseTo(c7[point.candidate.id], 12)
    }
    expect(points.find(({ candidate }) => candidate.id === 'other')?.inPool).toBe(false)
  })

  it('adjusts other results with the pool prior (C = pool mean rating, m = pool median reviews)', () => {
    const other = plotPoints(items).find(({ candidate }) => candidate.id === 'other')!
    const C = (4.5 + 4.0 + 5.0) / 3
    const m = 100
    expect(other.adjustedRating).toBeCloseTo((50 / (50 + m)) * 3.0 + (m / (50 + m)) * C, 12)
  })

  it('treats text-mode results (no match label) as the pool, and falls back to all items if the pool is empty', () => {
    const text = plotPoints([item('t1', null, 10, 4, 10), item('t2', null, 20, 5, 30)])
    expect(text.every(({ inPool }) => inPool)).toBe(true)

    const onlyOthers = plotPoints([item('o1', 'none', 10, 4, 10), item('o2', 'none', 20, 5, 30)])
    expect(onlyOthers).toHaveLength(2)
    expect(onlyOthers.every(({ inPool }) => !inPool)).toBe(true)
  })

  it('shows all points when there are 50 or fewer, and caps at 50 by match score otherwise', () => {
    const many = (n: number) => Array.from({ length: n }, (_, index) => ({
      candidate: { id: `p${index}`, match_score: index / n },
    }))
    expect(topPlotCandidates(many(50))).toHaveLength(50)
    expect(topPlotCandidates(many(51))).toHaveLength(50)
  })

  it('accepts real Candidate objects, where price, rating and review count may be missing', () => {
    const base: Candidate = {
      id: 'c1', title: 'Bottle', currency: 'USD', source: 'Store', link: '', image_url: '',
      match_label: 'identical', match_score: 0.9, top_reviews: [], price: 12, rating: 4.5,
    }
    const candidates: Candidate[] = [
      base,                                              // review_count missing: counts as 0
      { ...base, id: 'c2', price: 20, rating: 4, review_count: 8 },
      { ...base, id: 'c3', price: undefined },           // missing price: not plottable
      { ...base, id: 'c4', rating: undefined },          // missing rating: not plottable
    ]
    const points = plotPoints(candidates)
    const firstTitle: string = points[0].candidate.title // keeps the full Candidate type
    expect(firstTitle).toBe('Bottle')
    expect(points.map(({ candidate }) => candidate.id)).toEqual(['c1', 'c2'])
  })
})
