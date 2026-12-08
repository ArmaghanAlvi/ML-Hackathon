import type { MatchLabel } from '../types/api'
import { adjustRating, bayesianPrior, type RankInput } from './ranking'

export interface ScoredPlotCandidate {
  candidate: { match_score: number | null }
}

export function topPlotCandidates<T extends ScoredPlotCandidate>(
  candidates: T[],
  limit = 50,
): T[] {
  const hasScores = candidates.some(({ candidate }) => candidate.match_score != null)
  if (!hasScores) return candidates.slice(0, Math.max(0, limit))

  return candidates
    .map((candidate, index) => ({ candidate, index }))
    .sort((left, right) => {
      const leftScore = left.candidate.candidate.match_score
      const rightScore = right.candidate.candidate.match_score
      if (leftScore == null) return rightScore == null ? left.index - right.index : 1
      if (rightScore == null) return -1
      return rightScore - leftScore || left.index - right.index
    })
    .slice(0, Math.max(0, limit))
    .map(({ candidate }) => candidate)
}
export interface PlotPoint<T> {
  candidate: T
  adjustedRating: number
  /** In the C7 ranking pool (identical/similar, or any result in text mode); others are "Other results". */
  inPool: boolean
}

// The fields plotPoints reads. Optional fields mirror Candidate (types/api.ts), where they may be absent.
export interface PlotCandidateInput {
  id: string
  price?: number | null
  currency: string
  rating?: number | null
  review_count?: number | null
  match_label: MatchLabel | null
}

/** True if a candidate can be placed on the price/rating chart at all. */
export function isPlottable(candidate: PlotCandidateInput): boolean {
  return candidate.currency === 'USD' && candidate.price != null && candidate.price > 0 && candidate.rating != null
}

/** True if the candidate belongs to the C7 ranking pool (frontier, best value). */
export function isInRankingPool(candidate: PlotCandidateInput): boolean {
  return candidate.match_label == null || candidate.match_label === 'identical' || candidate.match_label === 'similar'
}

/**
 * Every plottable candidate with its adjusted rating. Pool candidates get exactly the C7 adjusted rating;
 * "Other results" get the same formula with the pool's prior (C, m), so all y-values are comparable and
 * the frontier/best value stay pool-only. If the pool has no rated item, the prior comes from all
 * plottable candidates.
 */
export function plotPoints<T extends PlotCandidateInput>(candidates: T[]): PlotPoint<T>[] {
  const plottable = candidates.filter(isPlottable)
  const toInput = (candidate: T): RankInput => ({
    id: candidate.id,
    price: candidate.price!,
    rating: candidate.rating ?? null,
    review_count: candidate.review_count ?? null,
  })
  const prior = bayesianPrior(plottable.filter(isInRankingPool).map(toInput)) ??
    bayesianPrior(plottable.map(toInput))
  if (prior == null) return []
  return plottable.map((candidate) => ({
    candidate,
    adjustedRating: adjustRating(candidate.rating!, candidate.review_count ?? null, prior),
    inPool: isInRankingPool(candidate),
  }))
}
