import { afterEach, describe, expect, it, vi } from 'vitest'
import { getHealth, getSearchErrorMessage } from './client'

describe('search error messages', () => {
  it('explains cache misses, exhausted quota, and empty results', () => {
    expect(getSearchErrorMessage(503, '{"detail":{"code":"cache_miss","message":"miss"}}'))
      .toBe("This photo isn't in the saved demo results")
    expect(getSearchErrorMessage(503, '{"detail":{"code":"quota_exhausted","message":"empty"}}'))
      .toBe('Search limit reached. Please try again later.')
    expect(getSearchErrorMessage(404, '{"detail":{"code":"no_results","message":"none"}}'))
      .toBe('No close matches found. Try a clearer photo or add a product name.')
  })

  it('preserves the existing status/body message for other errors', () => {
    const body = '{"detail":{"code":"upstream_error","message":"upstream failed"}}'
    expect(getSearchErrorMessage(502, body)).toBe(`search failed: 502 ${body}`)
    expect(getSearchErrorMessage(500, 'not json')).toBe('search failed: 500 not json')
  })
})

describe('getHealth', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  function stubFetchJson(body: unknown) {
    const fetchMock = vi.fn(async () => new Response(JSON.stringify(body), { status: 200 }))
    vi.stubGlobal('fetch', fetchMock)
    return fetchMock
  }

  it('parses a mock-mode health response', async () => {
    const fetchMock = stubFetchJson({ status: 'ok', mock: true, demo_cached: false })
    await expect(getHealth()).resolves.toEqual({ status: 'ok', mock: true, demo_cached: false })
    expect(fetchMock).toHaveBeenCalledWith('/health', expect.anything())
  })

  it('parses a live-mode health response', async () => {
    stubFetchJson({ status: 'ok', mock: false, demo_cached: true })
    await expect(getHealth()).resolves.toEqual({ status: 'ok', mock: false, demo_cached: true })
  })

  it('returns null when fetch rejects', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => { throw new TypeError('network down') }))
    await expect(getHealth()).resolves.toBeNull()
  })

  it('returns null for non-JSON or error responses', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response('<!doctype html>', { status: 200 })))
    await expect(getHealth()).resolves.toBeNull()
    vi.stubGlobal('fetch', vi.fn(async () => new Response('{}', { status: 500 })))
    await expect(getHealth()).resolves.toBeNull()
  })
})
