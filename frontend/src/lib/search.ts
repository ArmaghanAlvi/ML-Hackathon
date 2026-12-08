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

// How well one query term matches a field: 3 = a whole word, 2 = the start of a word ("hydro" in
// "hydroflask"), 1 = inside a word or across words written together ("flask" in "hydroflask",
// "hydroflask" in "Hydro Flask"; terms of 3+ characters only, so single letters don't match everything).
export const MIN_INFIX_TERM_LENGTH = 3

interface SearchField {
  words: Set<string>
  wordList: string[]
  compact: string
}

function searchField(value: string): SearchField {
  const wordList = normalizedWords(value)
  return { words: new Set(wordList), wordList, compact: wordList.join('') }
}

function termMatchStrength(term: string, field: SearchField): 0 | 1 | 2 | 3 {
  if (field.words.has(term)) return 3
  if (field.wordList.some((word) => word.startsWith(term))) return 2
  if (term.length >= MIN_INFIX_TERM_LENGTH && field.compact.includes(term)) return 1
  return 0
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
    const title = searchField(candidate.title)
    const seller = searchField(candidate.source)
    let titleScore = 0
    let sellerScore = 0
    let titleMatches = 0
    let sellerMatches = 0
    for (const term of terms) {
      const inTitle = termMatchStrength(term, title)
      const inSeller = termMatchStrength(term, seller)
      if (inTitle === 0 && inSeller === 0) return []
      titleScore += inTitle
      sellerScore += inSeller
      if (inTitle > 0) titleMatches += 1
      if (inSeller > 0) sellerMatches += 1
    }
    return [{ candidate, index, titleScore, sellerScore, titleMatches, sellerMatches }]
  })

  const mostRelevant = matches
    .sort((left, right) =>
      right.titleMatches - left.titleMatches ||
      right.titleScore - left.titleScore ||
      right.sellerMatches - left.sellerMatches ||
      right.sellerScore - left.sellerScore ||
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