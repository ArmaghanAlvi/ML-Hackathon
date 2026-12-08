import { getPaginationState } from '../lib/pagination'

interface Props {
  totalItems: number
  currentPage: number
  onPageChange: (page: number) => void
  onBottomPageChange?: (page: number) => void
}

const buttonStyle = 'min-h-11 min-w-11 rounded border border-slate-300 px-2 text-sm font-medium hover:bg-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-600 disabled:cursor-not-allowed disabled:opacity-40 dark:border-slate-700 dark:hover:bg-slate-800 dark:focus-visible:ring-sky-400'

export default function Pagination({ totalItems, currentPage, onPageChange, onBottomPageChange }: Props) {
  const pageState = getPaginationState(totalItems, currentPage)
  if (pageState.pageCount <= 1) return null

  function changePage(page: number) {
    onPageChange(page)
  }

  function changeFromBottom(page: number) {
    if (onBottomPageChange) onBottomPageChange(page)
    else onPageChange(page)
  }

  const isBottom = onBottomPageChange != null
  const handleChange = isBottom ? changeFromBottom : changePage
  const firstDisabled = pageState.page === 1
  const lastDisabled = pageState.page === pageState.pageCount

  return (
    <nav aria-label={isBottom ? 'Item list pages, bottom' : 'Item list pages, top'} className="flex flex-wrap items-center justify-between gap-2">
      <div className="flex items-center gap-1">
        <button type="button" aria-label="First page" disabled={firstDisabled} onClick={() => handleChange(1)} className={buttonStyle}>
          «
        </button>
        <button type="button" aria-label="Previous page" disabled={firstDisabled} onClick={() => handleChange(pageState.page - 1)} className={buttonStyle}>
          ‹
        </button>
      </div>
      <div className="flex items-center gap-1">
        {pageState.pageNumbers.map((page) => (
          <button
            key={page}
            type="button"
            aria-label={`Page ${page}`}
            aria-current={page === pageState.page ? 'page' : undefined}
            onClick={() => handleChange(page)}
            className={`${buttonStyle} ${page === pageState.page ? 'border-sky-700 bg-sky-700 text-white hover:bg-sky-800 dark:border-sky-400 dark:bg-sky-400 dark:text-slate-950 dark:hover:bg-sky-300' : ''}`}
          >
            {page}
          </button>
        ))}
      </div>
      <div className="flex items-center gap-1">
        <button type="button" aria-label="Next page" disabled={lastDisabled} onClick={() => handleChange(pageState.page + 1)} className={buttonStyle}>
          ›
        </button>
        <button type="button" aria-label="Last page" disabled={lastDisabled} onClick={() => handleChange(pageState.pageCount)} className={buttonStyle}>
          »
        </button>
      </div>
    </nav>
  )
}