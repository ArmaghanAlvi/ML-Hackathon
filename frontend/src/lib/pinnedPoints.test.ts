import { describe, expect, it } from 'vitest'
import { togglePinnedCandidateId } from './pinnedPoints'

describe('pinned scatter candidates', () => {
  it('toggles a candidate and drops the oldest when the six-card limit is reached', () => {
    expect(togglePinnedCandidateId(['a', 'b'], 'a')).toEqual(['b'])
    expect(togglePinnedCandidateId(['a', 'b', 'c', 'd', 'e', 'f'], 'g'))
      .toEqual(['b', 'c', 'd', 'e', 'f', 'g'])
  })
})