export type Theme = 'light' | 'dark'

export const THEME_STORAGE_KEY = 'snapshop-theme'

export interface ThemeStorage {
  getItem(key: string): string | null
  setItem(key: string, value: string): void
}

export function pickInitialTheme(savedChoice: Theme | null, prefersDark: boolean): Theme {
  if (savedChoice) return savedChoice
  return prefersDark ? 'dark' : 'light'
}

export function readThemeChoice(storage?: ThemeStorage): Theme | null {
  try {
    const choice = (storage ?? window.localStorage).getItem(THEME_STORAGE_KEY)
    return choice === 'light' || choice === 'dark' ? choice : null
  } catch {
    return null
  }
}

export function saveThemeChoice(theme: Theme, storage?: ThemeStorage): void {
  try {
    ;(storage ?? window.localStorage).setItem(THEME_STORAGE_KEY, theme)
  } catch {
    // Keep the in-memory theme usable when browser storage is unavailable.
  }
}