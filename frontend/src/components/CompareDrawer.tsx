import { useEffect, useRef, useState } from 'react'
import ProductCard from './ProductCard'
import { getCompareKey, useCompare } from './CompareContext'

export default function CompareDrawer() {
  const [open, setOpen] = useState(false)
  useEffect(() => {
  function handleOpenPanel(event: Event) {
    const panel = (event as CustomEvent<string>).detail

    setOpen(panel === 'compare')
  }

  window.addEventListener(
    'snapshop:open-panel',
    handleOpenPanel
  )

  return () => {
    window.removeEventListener(
      'snapshop:open-panel',
      handleOpenPanel
    )
  }
}, [])
  const { items, removeItem, clearAll } = useCompare()

  const tabRef = useRef<HTMLButtonElement>(null)
  const collapseRef = useRef<HTMLButtonElement>(null)

  function collapseDrawer() {
    setOpen(false)
  }

  useEffect(() => {
    if (!open) return

    collapseRef.current?.focus()

    function handleKeyDown(event: KeyboardEvent) {
      if (
        event.key === 'Escape' &&
        !event.defaultPrevented &&
        !document.querySelector('dialog[open]')
      ) {
        setOpen(false)
        tabRef.current?.focus()
      }
    }

    window.addEventListener('keydown', handleKeyDown)

    return () => {
      window.removeEventListener('keydown', handleKeyDown)
    }
  }, [open])

  return (
    <>
      {/* Vertical comparison tab */}
      <button
        ref={tabRef}
        type="button"
        onClick={() => setOpen(true)}
        aria-label={`Open comparison list, ${items.length} products`}
        aria-expanded={open}
        aria-controls="compare-drawer"
        tabIndex={open ? -1 : 0}
        aria-hidden={open}
        className={`fixed right-0 bottom-[40dvh] z-[60]
          hidden md:flex translate-y-1/2 items-center gap-2
          rounded-l-xl bg-sky-600 px-2.5 py-4
          text-sm font-semibold text-white shadow-lg
          hover:bg-sky-700
          focus-visible:ring-2 focus-visible:ring-sky-400
          transition-all duration-300
          motion-reduce:transition-none
          [writing-mode:vertical-rl]
          ${open
            ? 'pointer-events-none translate-x-full opacity-0'
            : 'translate-x-0 opacity-100'
          }`}
      >
        <span className="rotate-180">
          Compare ({items.length})
        </span>
      </button>

      {open && (
        <div
            className="fixed inset-0 z-[69] bg-transparent"
            onClick={() => setOpen(false)}
            aria-hidden="true"
        />
        )}
      {/* Slide-out comparison drawer */}
      <aside
        id="compare-drawer"
        aria-label="Product comparison"
        aria-hidden={!open}
        inert={!open}
        className={`fixed inset-y-0 right-0 z-[70]
          flex w-[min(92vw,420px)] flex-col
          border-l border-slate-200 bg-slate-50
          text-slate-900 shadow-2xl
          transition-transform duration-300 ease-in-out
          motion-reduce:transition-none
          dark:border-slate-700 dark:bg-slate-950
          dark:text-slate-100
          ${open ? 'translate-x-0' : 'translate-x-full'}`}
      >
        {/* Drawer header */}
        <div className="border-b border-slate-200
          bg-white p-4 dark:border-slate-800
          dark:bg-slate-900">

          <div className="flex items-center justify-between gap-3">
            <div>
              <h2 className="text-xl font-bold">
                Compare products
              </h2>

              <p className="mt-1 text-xs text-slate-500
                dark:text-slate-400">
                {items.length} {items.length === 1
                  ? 'product selected'
                  : 'products selected'}
              </p>
            </div>

            {/* Collapse button */}
            <button
              ref={collapseRef}
              type="button"
              onClick={() => {
                collapseDrawer()
                tabRef.current?.focus()
              }}
              title="Collapse comparison panel"
              aria-label="Collapse comparison panel"
              className="flex h-9 w-9 flex-none items-center
                justify-center rounded-lg border
                border-slate-300 hover:bg-slate-100
                dark:border-slate-700
                dark:hover:bg-slate-800"
            >
              <svg
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
                strokeLinecap="round"
                strokeLinejoin="round"
                className="h-5 w-5"
                aria-hidden="true"
              >
                <path d="m9 6 6 6-6 6" />
              </svg>
            </button>
          </div>

          {/* Clear all button */}
          <button
            type="button"
            disabled={items.length === 0}
            onClick={clearAll}
            className="mt-4 w-full rounded-lg border
              border-red-200 px-3 py-2 text-sm font-medium
              text-red-600 hover:bg-red-50
              disabled:cursor-not-allowed disabled:opacity-40
              dark:border-red-900 dark:text-red-400
              dark:hover:bg-red-950"
          >
            Clear all
          </button>
        </div>

        {/* Independently scrollable product list */}
        <div className="min-h-0 flex-1 space-y-3
          overflow-y-auto overscroll-contain p-3">

          {items.length === 0 ? (
            <div className="flex flex-col items-center
              justify-center gap-3 py-16 text-center">

              <svg
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.5"
                strokeLinecap="round"
                strokeLinejoin="round"
                className="h-12 w-12 text-slate-400"
                aria-hidden="true"
              >
                <rect x="3" y="3" width="7" height="18" rx="2" />
                <rect x="14" y="3" width="7" height="18" rx="2" />
              </svg>

              <p className="font-medium">
                No products selected
              </p>

              <p className="max-w-64 text-sm text-slate-500
                dark:text-slate-400">
                Click Compare on any product card to add it
                to your comparison list.
              </p>

              <button
                type="button"
                onClick={() => {
                  collapseDrawer()
                  tabRef.current?.focus()
                }}
                className="rounded-lg bg-sky-600 px-4 py-2
                  text-sm font-medium text-white
                  hover:bg-sky-700"
              >
                Continue browsing
              </button>
            </div>
          ) : (
            items.map((candidate) => (
              <div
                key={getCompareKey(candidate)}
                className="relative"
              >
                {/* Reuse the original product card */}
                <ProductCard
                  candidate={candidate}
                  preview
                  compareMode
                />

                {/* Remove product */}
                <button
                  type="button"
                  onClick={() => removeItem(candidate)}
                  aria-label={`Remove ${candidate.title} from comparison`}
                  title="Remove from comparison"
                  className="absolute right-2 top-2
                    flex h-7 w-7 items-center justify-center
                    rounded-full bg-slate-100
                    text-lg text-slate-500
                    hover:bg-red-100 hover:text-red-600
                    dark:bg-slate-800 dark:text-slate-400
                    dark:hover:bg-red-950
                    dark:hover:text-red-400"
                >
                  &times;
                </button>
              </div>
            ))
          )}
        </div>

        {/* Drawer footer */}
        <div className="border-t border-slate-200
          bg-white p-3 text-center text-xs
          text-slate-500 dark:border-slate-800
          dark:bg-slate-900 dark:text-slate-400">
          Your selected products stay here while you browse.
        </div>
      </aside>
    </>
  )
}