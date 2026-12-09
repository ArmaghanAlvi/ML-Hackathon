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

export interface HealthStatus {
  status: string
  mock: boolean
  demo_cached: boolean
}

// GET /health (same origin). Returns null on any network, HTTP or parse error; never throws.
export async function getHealth(): Promise<HealthStatus | null> {
  try {
    const res = await fetch('/health', { cache: 'no-store' })
    if (!res.ok) return null
    const body = (await res.json()) as Partial<HealthStatus> | null
    if (!body || typeof body.mock !== 'boolean') return null
    return {
      status: typeof body.status === 'string' ? body.status : '',
      mock: body.mock,
      demo_cached: body.demo_cached === true,
    }
  } catch {
    return null
  }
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
