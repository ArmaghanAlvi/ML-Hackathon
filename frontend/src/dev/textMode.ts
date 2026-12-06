import type { SearchResponse } from '../types/api'

export function toTextModeResponse(response: SearchResponse): SearchResponse {
  return {
    ...response,
    mode: 'text',
    detections: [],
    selected_box: null,
    candidates: response.candidates.map((candidate) => ({
      ...candidate,
      match_label: null,
      match_score: null,
    })),
  }
}