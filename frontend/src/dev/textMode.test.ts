import { describe, expect, it } from 'vitest'
import mock from '@shared/mocks/search_response.json'
import type { SearchResponse } from '../types/api'
import { toTextModeResponse } from './textMode'

describe('mock text-mode response', () => {
  it('marks the response as text mode and removes all visual match fields', () => {
    const response = toTextModeResponse(mock as SearchResponse)

    expect(response.mode).toBe('text')
    expect(response.detections).toEqual([])
    expect(response.selected_box).toBeNull()
    expect(response.candidates.length).toBeGreaterThan(0)
    expect(response.candidates.every((candidate) =>
      candidate.match_label === null && candidate.match_score === null,
    )).toBe(true)
    expect((mock as SearchResponse).mode).not.toBe('text')
  })
})