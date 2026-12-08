// Owner: Stream D · Roadmap: Stage 5a (mocks), 5g (switch to live API)
// Purpose: the only place the frontend talks to the backend (contract C1).
// VITE_USE_MOCKS: "true" (or unset) → return the canonical @shared mock after 800 ms;
//                 "false" → POST /api/search (Vite proxies /api to :8000 in dev).
import mock from '@shared/mocks/search_response.json'
import type { SearchRequest, SearchResponse } from '../types/api'
import { toTextModeResponse } from '../dev/textMode'

export const USE_MOCKS = import.meta.env.VITE_USE_MOCKS !== 'false'
const MOCK_DELAY_MS = 800
const NO_RESULTS_MESSAGE = 'No close matches found. Try a clearer photo or add a product name.'

export function getSearchErrorMessage(status: number, responseBody: string): string {
  let code: string | undefined
  try {
    const body = JSON.parse(responseBody) as { detail?: { code?: unknown } }
    if (typeof body.detail?.code === 'string') code = body.detail.code
  } catch {
    // Keep the original response text in the fallback message.
  }

  if (code === 'cache_miss') return "This photo isn't in the saved demo results"
  if (code === 'quota_exhausted') return 'Search limit reached. Please try again later.'
  if (code === 'no_results') return NO_RESULTS_MESSAGE
  return `search failed: ${status} ${responseBody}`
}

export async function search(req: SearchRequest): Promise<SearchResponse> {
  if (USE_MOCKS) {
    await new Promise((resolve) => setTimeout(resolve, MOCK_DELAY_MS))
    const mockResponse = mock as SearchResponse
    return req.image_base64 || req.image_url?.trim()
      ? mockResponse
      : toTextModeResponse(mockResponse)
  }
  const res = await fetch('/api/search', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(req),
  })
  if (!res.ok) {
    throw new Error(getSearchErrorMessage(res.status, await res.text()))
  }
  const response = (await res.json()) as SearchResponse
  if (response.candidates.length === 0) throw new Error(NO_RESULTS_MESSAGE)
  return response
}
