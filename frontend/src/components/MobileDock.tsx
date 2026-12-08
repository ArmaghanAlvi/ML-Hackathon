import { useEffect, useState } from 'react'
import { useCompare } from './CompareContext'

export default function MobileDock() {
  const { items } = useCompare()

  const [canScrollUp, setCanScrollUp] = useState(false)

  useEffect(() => {
    function handleScroll() {
      setCanScrollUp(window.scrollY > 400)
    }

    handleScroll()

    window.addEventListener('scroll', handleScroll, {
      passive: true,
    })

    return () => {
      window.removeEventListener('scroll', handleScroll)
    }
  }, [])

  function openPanel(panel: 'summary' | 'ml' | 'compare') {
    window.dispatchEvent(
      new CustomEvent('snapshop:open-panel', {
        detail: panel,
      })
    )
  }

  function scrollToTop() {
    window.scrollTo({
      top: 0,
      behavior: window.matchMedia(
        '(prefers-reduced-motion: reduce)'
      ).matches
        ? 'instant'
        : 'smooth',
    })
  }

  const buttonClass = `flex min-h-11 min-w-11 flex-col
    items-center justify-center gap-1 rounded-lg
    px-2 py-1.5 text-[10px] font-medium
    text-white transition-colors hover:bg-white/15
    active:bg-white/25
    focus-visible:outline-none
    focus-visible:ring-2 focus-visible:ring-white`

  const iconClass = 'h-5 w-5'

  return (
    <nav
      aria-label="Quick actions"
      className="fixed inset-x-3
        bottom-[calc(12px+env(safe-area-inset-bottom))]
        z-[60] mx-auto flex max-w-md
        items-center gap-1 rounded-2xl
        border border-sky-500 bg-sky-600
        p-1.5 shadow-xl
        dark:bg-sky-700 md:hidden"
    >
      {/* Summary */}
      <button
        type="button"
        className={buttonClass}
        onClick={() => openPanel('summary')}
        aria-label="Open search summary"
      >
        <svg
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.8"
          strokeLinecap="round"
          strokeLinejoin="round"
          className={iconClass}
          aria-hidden="true"
        >
          <path d="M3 3v18h18" />
          <path d="M8 16v-5M13 16V7M18 16V4" />
        </svg>
        Summary
      </button>

      {/* ML Insights */}
      <button
        type="button"
        className={buttonClass}
        onClick={() => openPanel('ml')}
        aria-label="Open ML insights"
      >
        <svg
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.8"
          strokeLinecap="round"
          strokeLinejoin="round"
          className={iconClass}
          aria-hidden="true"
        >
          <rect x="5" y="5" width="14" height="14" rx="3" />
          <rect x="9" y="9" width="6" height="6" rx="1" />
          <path d="M9 2v3M15 2v3M9 19v3M15 19v3" />
          <path d="M2 9h3M2 15h3M19 9h3M19 15h3" />
        </svg>
        ML Insights
      </button>

      {/* Separates left and right groups */}
      <div className="flex-1" />

      {/* Compare */}
      <button
        type="button"
        className={buttonClass}
        onClick={() => openPanel('compare')}
        aria-label={`Compare ${items.length} products`}
      >
        <div className="relative">
          <svg
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="1.8"
            strokeLinecap="round"
            strokeLinejoin="round"
            className={iconClass}
            aria-hidden="true"
          >
            <rect x="3" y="4" width="7" height="16" rx="1.5" />
            <rect x="14" y="4" width="7" height="16" rx="1.5" />
          </svg>

          {items.length > 0 && (
            <span className="absolute -right-2.5 -top-1.5
              flex h-4 min-w-4 items-center justify-center
              rounded-full bg-white px-1 text-[9px]
              font-bold text-sky-700">
              {items.length}
            </span>
          )}
        </div>

        Compare
      </button>

      {/* Vertical divider */}
      <div className="mx-0.5 h-8 w-px bg-white/25" />

      {/* Back to Top */}
      <button
        type="button"
        onClick={scrollToTop}
        disabled={!canScrollUp}
        aria-label="Back to top"
        className={`${buttonClass}
          disabled:cursor-default disabled:opacity-35`}
      >
        <svg
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
          className={iconClass}
          aria-hidden="true"
        >
          <path d="M12 19V5M5 12l7-7 7 7" />
        </svg>

        Top
      </button>
    </nav>
  )
}