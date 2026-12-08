// Owner: Stream D · Roadmap: Stage 5d
// Purpose: one compact, clickable product row (title, price, rating) that jumps to the full item card.
// Shared by the top-pick lists and the pinned graph points, so both look and behave the same.
import type { Candidate } from '../types/api'

interface Props {
  candidate: Candidate
  onSelect: (candidateId: string) => void
  /** 1-based position shown on the left (top picks); omitted for pinned items. */
  position?: number
}

export function formatCompactPrice(candidate: Candidate): string {
  if (candidate.price == null) return 'No price'
  try {
    return new Intl.NumberFormat('en-US', { style: 'currency', currency: candidate.currency }).format(candidate.price)
  } catch {
    return `${candidate.price.toFixed(2)} ${candidate.currency || ''}`.trim()
  }
}

export default function CompactItemRow({ candidate, onSelect, position }: Props) {
  return (
    <button
      type="button"
      aria-label={`Go to ${candidate.title || 'Untitled product'} in the item list`}
      onClick={() => onSelect(candidate.id)}
      className="flex min-h-11 w-full min-w-0 items-center gap-3 rounded-lg border border-slate-300 bg-slate-50 px-3 py-2 text-left text-sm shadow-sm transition-colors hover:border-sky-400 hover:bg-sky-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-600 dark:border-slate-700 dark:bg-slate-900 dark:hover:border-sky-500 dark:hover:bg-slate-800 dark:focus-visible:ring-sky-400"    >
      {position != null && (
        <span className="w-5 flex-none text-right text-xs text-slate-500 dark:text-slate-400">{position}</span>
      )}
      <span className="min-w-0 flex-1 truncate" title={candidate.title}>
        {candidate.title || 'Untitled product'}
      </span>
      <span className="flex-none font-medium">{formatCompactPrice(candidate)}</span>
      <span className="w-20 flex-none text-right text-slate-600 dark:text-slate-300">
        {candidate.rating == null ? 'No rating' : `★ ${candidate.rating.toFixed(1)}`}
      </span>
    </button>
  )
}
