import type { Candidate } from '../types/api'
import type { CandidateSort } from './filters'

const LABEL_ORDER = { identical: 0, similar: 1, none: 2 } as const

function normalizedWords(value: string): string[] {
  return value
    .toLocaleLowerCase('en-US')
    .replace(/[^\p{L}\p{N}]+/gu, ' ')
    .trim()
    .split(/\s+/)
    .filter(Boolean)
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

function compareBySort(left: Candidate, right: Candidate, sortBy: CandidateSort): number {
  if (sortBy === 'price') return compareNullable(left.price, right.price, false)
  if (sortBy === 'adjusted_rating') return compareNullable(left.adjusted_rating, right.adjusted_rating, true)
  if (sortBy === 'review_count') return compareNullable(left.review_count, right.review_count, true)
  return compareNullable(left.match_score, right.match_score, true)
}

export function searchCandidates(
  candidates: Candidate[],
  query: string,
  sortBy: CandidateSort,
  limit = 50,
): Candidate[] {
  const terms = [...new Set(normalizedWords(query))]
  if (terms.length === 0) return candidates

  const matches = candidates.flatMap((candidate, index) => {
    const titleWords = new Set(normalizedWords(candidate.title))
    const sellerWords = new Set(normalizedWords(candidate.source))
    const titleMatches = terms.filter((term) => titleWords.has(term)).length
    const sellerMatches = terms.filter((term) => sellerWords.has(term)).length
    const matchedTerms = terms.filter((term) => titleWords.has(term) || sellerWords.has(term)).length
    if (matchedTerms < terms.length) return []
    return [{ candidate, index, matchedTerms, titleMatches, sellerMatches }]
  })

  const mostRelevant = matches
    .sort((left, right) =>
      right.matchedTerms - left.matchedTerms ||
      right.titleMatches - left.titleMatches ||
      right.sellerMatches - left.sellerMatches ||
      left.index - right.index,
    )
    .slice(0, Math.max(0, limit))
  const relevanceOrder = new Map(
    mostRelevant.map(({ candidate }, index) => [candidate.id, index]),
  )

  return mostRelevant
    .slice()
    .sort((left, right) => {
      if (left.candidate.match_label != null && right.candidate.match_label != null) {
        const labelOrder = LABEL_ORDER[left.candidate.match_label] - LABEL_ORDER[right.candidate.match_label]
        if (labelOrder !== 0) return labelOrder
      }
      return compareBySort(left.candidate, right.candidate, sortBy) ||
        relevanceOrder.get(left.candidate.id)! - relevanceOrder.get(right.candidate.id)!
    })
    .map(({ candidate }) => candidate)
}