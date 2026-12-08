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