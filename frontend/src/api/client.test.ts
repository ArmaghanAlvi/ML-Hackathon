import { describe, expect, it } from 'vitest'
import { getSearchErrorMessage } from './client'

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