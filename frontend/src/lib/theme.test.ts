import { describe, expect, it } from 'vitest'
import {
  pickInitialTheme,
  readThemeChoice,
  saveThemeChoice,
  THEME_STORAGE_KEY,
  type ThemeStorage,
} from './theme'

describe('theme selection and persistence', () => {
  it('prefers a saved choice, then the device preference, then light', () => {
    expect(pickInitialTheme('light', true)).toBe('light')
    expect(pickInitialTheme('dark', false)).toBe('dark')
    expect(pickInitialTheme(null, true)).toBe('dark')
    expect(pickInitialTheme(null, false)).toBe('light')
  })

  it('reads and saves choices under the SnapShop key', () => {
    const values = new Map<string, string>()
    const storage: ThemeStorage = {
      getItem: (key) => values.get(key) ?? null,
      setItem: (key, value) => { values.set(key, value) },
    }

    expect(readThemeChoice(storage)).toBeNull()
    saveThemeChoice('dark', storage)
    expect(values.get(THEME_STORAGE_KEY)).toBe('dark')
    expect(readThemeChoice(storage)).toBe('dark')
  })

  it('ignores invalid and unavailable storage values', () => {
    const invalidStorage: ThemeStorage = {
      getItem: () => 'system',
      setItem: () => undefined,
    }
    const blockedStorage: ThemeStorage = {
      getItem: () => { throw new Error('blocked') },
      setItem: () => { throw new Error('blocked') },
    }

    expect(readThemeChoice(invalidStorage)).toBeNull()
    expect(readThemeChoice(blockedStorage)).toBeNull()
    expect(() => saveThemeChoice('dark', blockedStorage)).not.toThrow()
  })
})