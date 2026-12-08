import { describe, expect, it } from 'vitest'
import { getPaginationState } from './pagination'

describe('pagination windows and clamping', () => {
  it('shows five page numbers at the start, middle, and end', () => {
    expect(getPaginationState(250, 1).pageNumbers).toEqual([1, 2, 3, 4, 5])
    expect(getPaginationState(250, 5).pageNumbers).toEqual([3, 4, 5, 6, 7])
    expect(getPaginationState(250, 10).pageNumbers).toEqual([6, 7, 8, 9, 10])
  })

  it('shows fewer numbers when there are fewer than five pages and none for one page', () => {
    expect(getPaginationState(76, 2).pageNumbers).toEqual([1, 2, 3, 4])
    expect(getPaginationState(25, 1)).toMatchObject({ pageCount: 1, pageNumbers: [1] })
    expect(getPaginationState(0, 9)).toMatchObject({ page: 1, pageCount: 0, pageNumbers: [] })
  })

  it('clamps requested pages and returns item range boundaries', () => {
    expect(getPaginationState(61, 0)).toMatchObject({
      page: 1,
      startIndex: 0,
      endIndex: 25,
    })
    expect(getPaginationState(61, 2)).toMatchObject({
      page: 2,
      startIndex: 25,
      endIndex: 50,
    })
    expect(getPaginationState(61, 99)).toMatchObject({
      page: 3,
      startIndex: 50,
      endIndex: 61,
    })
  })

  it('needs a second page (so the page selector shows) as soon as there are more than 25 items', () => {
    expect(getPaginationState(25, 1).pageCount).toBe(1)
    expect(getPaginationState(26, 1)).toMatchObject({ pageCount: 2, pageNumbers: [1, 2], endIndex: 25 })
    expect(getPaginationState(26, 2)).toMatchObject({ startIndex: 25, endIndex: 26 })
    expect(getPaginationState(30, 1).pageCount).toBe(2) // the backend returns at most 30 candidates
  })
})
