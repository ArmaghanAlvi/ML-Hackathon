import type { Candidate, SearchResponse } from '../types/api'

// reviews_scanned is part of Candidate (contract C1) since CP1.
export type DevCandidate = Candidate

export interface Suggestion {
  keyword: string
  candidate_ids: string[]
}

export interface DevSearchResponse extends Omit<SearchResponse, 'candidates'> {
  candidates: DevCandidate[]
  suggestions?: Suggestion[]
}
