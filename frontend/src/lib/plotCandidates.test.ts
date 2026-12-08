import { describe, expect, it } from 'vitest'
import { topPlotCandidates } from './plotCandidates'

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