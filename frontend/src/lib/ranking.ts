// Contract C7 ranking (see docs/contracts.md): client-side mirror of backend/app/services/ranking.py,
// used by the ValueScatter weight slider. Must pass shared/ranking_test_vectors.json.
// Owner: Stream D · Roadmap: Stage 5e
//
// Callers provide the identical|similar candidates. Prices <= 0 are excluded; rating-based
// calculations also require a rating.

export const RANKING_STUB = true // set to false when implemented (Stream D, Stage 5e)

export interface RankInput {
  id: string
  price: number
  rating: number | null
  review_count: number | null
}

export interface RankOutput {
  adjusted_rating: Record<string, number>
  top_cheapest: string[]
  top_rated: string[]
  frontier: string[]
  best_value: string[]
}

function pricePool(candidates: RankInput[]): RankInput[] {
  return candidates.filter((candidate) => candidate.price > 0)
}

function ratedPool(candidates: RankInput[]): RankInput[] {
  return pricePool(candidates).filter((candidate) => candidate.rating != null)
}

function reviewCount(candidate: RankInput): number {
  return candidate.review_count ?? 0
}

function median(values: number[]): number {
  const sorted = [...values].sort((a, b) => a - b)
  const middle = Math.floor(sorted.length / 2)
  if (sorted.length % 2 === 1) return sorted[middle]
  return (sorted[middle - 1] + sorted[middle]) / 2
}

export interface BayesianPrior {
  /** C: mean rating of the priced, rated pool. */
  meanRating: number
  /** m: median review count of that pool (null counts as 0), at least 1. */
  priorCount: number
}

/** The prior (C, m) that bayesianAverage uses, or null if no candidate is priced and rated. */
export function bayesianPrior(candidates: RankInput[]): BayesianPrior | null {
  const pool = ratedPool(candidates)
  if (pool.length === 0) return null
  return {
    meanRating: pool.reduce((sum, candidate) => sum + candidate.rating!, 0) / pool.length,
    priorCount: Math.max(1, median(pool.map(reviewCount))),
  }
}

/** adj = (v/(v+m))·R + (m/(v+m))·C for one rating with v reviews, under a given prior. */
export function adjustRating(rating: number, reviews: number | null, prior: BayesianPrior): number {
  const count = reviews ?? 0
  return (count / (count + prior.priorCount)) * rating +
    (prior.priorCount / (count + prior.priorCount)) * prior.meanRating
}

/** adj = (v/(v+m))·R + (m/(v+m))·C, using only priced, rated candidates. */
export function bayesianAverage(candidates: RankInput[]): Record<string, number> {
  const prior = bayesianPrior(candidates)
  if (prior == null) return {}

  return Object.fromEntries(
    ratedPool(candidates).map((candidate) => [
      candidate.id,
      adjustRating(candidate.rating!, candidate.review_count, prior),
    ]),
  )
}

/** Ids not dominated: A dominates B if price_A <= price_B and adj_A >= adj_B, at least one strict. */
export function paretoFrontier(candidates: RankInput[], adjusted: Record<string, number>): string[] {
  const pool = ratedPool(candidates).filter((candidate) => adjusted[candidate.id] != null)
  return pool
    .filter((candidate) =>
      !pool.some((other) =>
        other.id !== candidate.id &&
        other.price <= candidate.price &&
        adjusted[other.id] >= adjusted[candidate.id] &&
        (other.price < candidate.price || adjusted[other.id] > adjusted[candidate.id]),
      ),
    )
    .map((candidate) => candidate.id)
}

/** w·norm(adj) + (1−w)·(1 − norm(log(price))); norm = min-max over pool, 0.5 if all equal. */
export function weightedValue(
  candidates: RankInput[],
  adjusted: Record<string, number>,
  weight = 0.5,
): Record<string, number> {
  const pool = ratedPool(candidates).filter((candidate) => adjusted[candidate.id] != null)
  if (pool.length === 0) return {}

  const ratings = pool.map((candidate) => adjusted[candidate.id])
  const logPrices = pool.map((candidate) => Math.log(candidate.price))
  const minRating = Math.min(...ratings)
  const maxRating = Math.max(...ratings)
  const minLogPrice = Math.min(...logPrices)
  const maxLogPrice = Math.max(...logPrices)
  const normalize = (value: number, min: number, max: number) =>
    min === max ? 0.5 : (value - min) / (max - min)

  return Object.fromEntries(
    pool.map((candidate, index) => {
      const ratingNorm = normalize(ratings[index], minRating, maxRating)
      const priceNorm = normalize(logPrices[index], minLogPrice, maxLogPrice)
      return [candidate.id, weight * ratingNorm + (1 - weight) * (1 - priceNorm)]
    }),
  )
}

/** top_cheapest: 3 lowest prices; top_rated: 3 highest adj (ties → higher v); best_value: 3 highest weightedValue. */
export function topKLists(candidates: RankInput[], weight = 0.5, k = 3): RankOutput {
  const cheapest = pricePool(candidates)
    .slice()
    .sort((a, b) => a.price - b.price)
    .slice(0, k)
    .map((candidate) => candidate.id)
  const adjusted = bayesianAverage(candidates)
  const rated = ratedPool(candidates).filter((candidate) => adjusted[candidate.id] != null)
  const topRated = rated
    .slice()
    .sort((a, b) =>
      adjusted[b.id] - adjusted[a.id] ||
      reviewCount(b) - reviewCount(a),
    )
    .slice(0, k)
    .map((candidate) => candidate.id)
  const frontier = paretoFrontier(rated, adjusted)
  const values = weightedValue(rated, adjusted, weight)
  const bestValue = rated
    .slice()
    .sort((a, b) => values[b.id] - values[a.id])
    .slice(0, k)
    .map((candidate) => candidate.id)

  return {
    adjusted_rating: adjusted,
    top_cheapest: cheapest,
    top_rated: topRated,
    frontier,
    best_value: bestValue,
  }
}
