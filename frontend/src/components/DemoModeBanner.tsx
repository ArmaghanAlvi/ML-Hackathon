// Owner: Stream D. Shows a dismissible notice when the backend reports mock mode (GET /health → mock: true),
// e.g. the portfolio deploy, which returns the same sample response for every search.
// Renders nothing while loading, on error, when mock is false, or when the frontend itself uses mocks
// (the header's "mock data" badge covers that case).
import { useEffect, useState } from 'react'
import { USE_MOCKS, getHealth } from '../api/client'

const DEMO_MODE_TEXT =
  'Demo mode: live search is turned off. Every search returns the same sample results from the hackathon build (a TI-84 Plus CE calculator).'

export default function DemoModeBanner() {
  const [backendMock, setBackendMock] = useState(false)
  const [dismissed, setDismissed] = useState(false)

  useEffect(() => {
    if (USE_MOCKS) return
    let active = true
    getHealth().then((health) => {
      if (active && health?.mock === true) setBackendMock(true)
    })
    return () => {
      active = false
    }
  }, [])

  if (USE_MOCKS || !backendMock || dismissed) return null

  return (
    <div
      role="status"
      className="border-b border-amber-300 bg-amber-100 text-amber-900 dark:border-amber-900 dark:bg-amber-950 dark:text-amber-200"
    >
      <div className="mx-auto flex max-w-5xl items-start gap-2 px-4 py-2">
        <p className="min-w-0 flex-1 break-words text-xs leading-5 sm:text-sm">{DEMO_MODE_TEXT}</p>
        <button
          type="button"
          aria-label="Dismiss demo mode notice"
          onClick={() => setDismissed(true)}
          className="-my-1 inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-full hover:bg-amber-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-amber-600 dark:hover:bg-amber-900 dark:focus-visible:ring-amber-400"
        >
          <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" className="h-4 w-4">
            <path strokeLinecap="round" d="M6 6l12 12M18 6L6 18" />
          </svg>
        </button>
      </div>
    </div>
  )
}
