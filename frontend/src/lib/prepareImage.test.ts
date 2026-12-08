import { describe, expect, it } from 'vitest'
import { MAX_SIDE_PX, SHRINK_ABOVE_BYTES, fitWithin, needsShrink } from './prepareImage'

describe('needsShrink', () => {
  it('leaves small JPEG/PNG files alone so cached demo photos keep their exact bytes', () => {
    expect(needsShrink({ size: 993_021, type: 'image/jpeg' })).toBe(false) // largest demo photo
    expect(needsShrink({ size: 250_000, type: 'image/png' })).toBe(false)
    expect(needsShrink({ size: SHRINK_ABOVE_BYTES, type: 'image/jpeg' })).toBe(false)
  })

  it('shrinks big photos and any type the backend may not read (HEIC, unknown)', () => {
    expect(needsShrink({ size: SHRINK_ABOVE_BYTES + 1, type: 'image/jpeg' })).toBe(true)
    expect(needsShrink({ size: 4_800_000, type: 'image/jpeg' })).toBe(true) // 12 MP phone photo
    expect(needsShrink({ size: 900_000, type: 'image/heic' })).toBe(true)
    expect(needsShrink({ size: 900_000, type: 'image/webp' })).toBe(true)
    expect(needsShrink({ size: 900_000, type: '' })).toBe(true)
  })
})

describe('fitWithin', () => {
  it('scales the long side down to the limit and keeps the aspect ratio', () => {
    expect(fitWithin(4032, 3024)).toEqual({ width: MAX_SIDE_PX, height: 1200 })
    expect(fitWithin(3024, 4032)).toEqual({ width: 1200, height: MAX_SIDE_PX })
  })

  it('never upscales and handles degenerate sizes', () => {
    expect(fitWithin(1200, 800)).toEqual({ width: 1200, height: 800 })
    expect(fitWithin(1600, 1600)).toEqual({ width: 1600, height: 1600 })
    expect(fitWithin(10000, 1)).toEqual({ width: 1600, height: 1 })
    expect(fitWithin(0, 0)).toEqual({ width: 0, height: 0 })
  })
})
