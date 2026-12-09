// Owner: Stream D · Roadmap: Stage 5a. Routes: / (Home), /results.
import { useEffect, useRef, useState } from 'react'
import { Link, Route, Routes } from 'react-router-dom'
import { USE_MOCKS, search } from './api/client'
import type { ImageInputValue } from './components/ImageInput'
import Home from './pages/Home'
import Results from './pages/Results'
import type { SearchResponse } from './types/api'
import ThemeToggle from './components/ThemeToggle'
import { pickInitialTheme, readThemeChoice, saveThemeChoice, type Theme } from './lib/theme'
import BackToTop from './components/BackToTop'
import { useToast } from './components/Toast'
import CompareDrawer from './components/CompareDrawer'
import DemoModeBanner from './components/DemoModeBanner'

interface SearchResult {
  response: SearchResponse
  imageSrc: string | null
}

export default function App() {
  const showToast = useToast()
  const [theme, setTheme] = useState<Theme>(() => {
    let prefersDark = false
    try {
      prefersDark = window.matchMedia('(prefers-color-scheme: dark)').matches
    } catch {
      prefersDark = false
    }
    return pickInitialTheme(readThemeChoice(), prefersDark)
  })
  const [draft, setDraft] = useState<ImageInputValue>({
    request: { image_base64: null, image_url: null, text: '', box: null },
    previewSrc: null,
  })
  const [result, setResult] = useState<SearchResult | null>(null)
  const [searching, setSearching] = useState(false)
  const [searchError, setSearchError] = useState<string | null>(null)
  const searchId = useRef(0)

  useEffect(() => {
    document.documentElement.classList.toggle('dark', theme === 'dark')
  }, [theme])

  function toggleTheme() {
    const nextTheme = theme === 'dark' ? 'light' : 'dark'
    setTheme(nextTheme)
    saveThemeChoice(nextTheme)
  }

  async function runSearch(value: ImageInputValue) {
    const requestId = ++searchId.current
    setDraft(value)
    setSearching(true)
    setSearchError(null)

    try {
      const response = await search(value.request)
      if (requestId === searchId.current) {
        setResult({ response, imageSrc: value.previewSrc })

        showToast(
          USE_MOCKS
            ? 'Mock search complete.'
            : 'Search complete. Results are ready!',
          'success'
        )
      }
    } catch (e) {
      if (requestId === searchId.current) {
        setSearchError(e instanceof Error ? e.message : String(e))

        showToast(
          'Search failed. Please try again.',
          'error'
        )
      }
    } finally {
      if (requestId === searchId.current) setSearching(false)
    }
  }

  return (
    <div className="min-h-screen bg-slate-200 text-slate-900 dark:bg-slate-950 dark:text-slate-100">
      <header className="flex items-center justify-between border-b border-slate-200 px-4 py-3 dark:border-slate-800">
        <div className="flex items-center gap-2">
          <Link to="/" className="font-semibold">
            SnapShop
          </Link>
          <ThemeToggle theme={theme} onToggle={toggleTheme} />
        </div>
        <nav className="flex items-center gap-3 text-sm">
          {USE_MOCKS && <span className="rounded bg-amber-200 px-2 py-0.5 text-amber-900">mock data</span>}
        </nav>
      </header>
      <DemoModeBanner />
      <main className="mx-auto max-w-5xl p-4">
        <Routes>
          <Route
            path="/"
            element={
              <Home
                value={draft}
                onChange={setDraft}
                onSearch={runSearch}
                loading={searching}
                error={searchError}
              />
            }
          />
          <Route
            path="/results"
            element={
              <Results
                value={draft}
                onChange={setDraft}
                onSearch={runSearch}
                result={result}
                loading={searching}
                error={searchError}
              />
            }
          />
        </Routes>
      </main>
      <BackToTop />
      <CompareDrawer />
    </div>
  )
}
