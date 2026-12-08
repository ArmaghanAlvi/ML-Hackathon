// Owner: Stream D · Roadmap: Stage 5d
// Purpose: one candidate: image, title, price, listed + adjusted rating, store link, match label.
import { useId, useState } from 'react'
import type { Candidate, MatchLabel } from '../types/api'
import type { DevCandidate } from '../dev/types'
import ProductImage from './ProductImage'
import { useCompare } from './CompareContext'

interface Props {
  candidate: Candidate & Pick<DevCandidate, 'reviews_scanned'>
  preview?: boolean
  id?: string
  highlighted?: boolean
  compareMode?: boolean
}

export function formatPrice(c: Candidate): string {
  if (c.price == null) return 'No price'

  try {
    return new Intl.NumberFormat('en-US', { style: 'currency', currency: c.currency }).format(c.price)
  } catch {
    return `${c.price.toFixed(2)} ${c.currency || ''}`.trim()
  }
}

const matchBadgeStyle: Record<MatchLabel, string> = {
  identical: 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300',
  similar: 'bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300',
  none: 'bg-slate-200 text-slate-800 dark:bg-slate-700 dark:text-slate-200',
}

const matchLabel: Record<Exclude<MatchLabel, 'none'>, string> = {
  identical: 'Likely match',
  similar: 'Similar product',
}

const matchTooltip: Record<Exclude<MatchLabel, 'none'>, string> = {
  identical: 'Based on image similarity, not verified',
  similar: 'Same kind of product, probably a different model',
}

export default function ProductCard({
  candidate: c,
  preview = false,
  id,
  highlighted = false,
  compareMode = false,
}: Props) {
  const { isAdded, addItem, removeItem } = useCompare()
  const added = isAdded(c)  
  const [expanded, setExpanded] = useState(false)
  const detailsId = useId()
  const showDetails = preview || expanded

  return (
    <article
      id={id}
      className={`min-w-0 rounded-lg border border-slate-200 bg-white p-4 shadow-sm transition-shadow dark:border-slate-800 dark:bg-slate-900 ${highlighted ? 'ring-2 ring-sky-500 ring-offset-2 dark:ring-offset-slate-950' : ''}`}
    >
      <div className={`flex items-start gap-3 ${compareMode ? 'pr-8' : ''}`}>
      {c.image_url && (
        <ProductImage key={c.image_url} src={c.image_url} title={c.title || 'Product image'} />
      )}
      {!c.image_url && (
        <div aria-hidden="true" className="flex h-24 w-24 flex-none items-center justify-center rounded bg-slate-100 text-xs text-slate-500 dark:bg-slate-800 dark:text-slate-400">
          No image
        </div>
      )}
      <div className="min-w-0 flex-1 space-y-2 text-sm">
        {c.match_label != null && c.match_label !== 'none' && (
          <span
            title={matchTooltip[c.match_label]}
            aria-label={`${matchLabel[c.match_label]}. ${matchTooltip[c.match_label]}`}
            className={`inline-flex rounded-full px-2.5 py-1 text-xs font-semibold ${matchBadgeStyle[c.match_label]}`}
          >
            {matchLabel[c.match_label]}
          </span>
        )}
        <h3 className={`font-semibold ${showDetails ? '' : 'line-clamp-2'}`}>
          {c.title || 'Untitled product'}
        </h3>
        <p className="text-lg font-bold">{formatPrice(c)}</p>
        <p className="text-slate-600 dark:text-slate-400">
          {c.rating == null ? 'No rating' : `★ ${c.rating.toFixed(1)}`}
          {' · '}
          {c.review_count == null ? 'No review count' : `${c.review_count.toLocaleString()} reviews`}
        </p>
        {c.adjusted_rating != null && (
          <p title="Accounts for how many reviews a product has" className="text-slate-600 dark:text-slate-400">
            Adjusted rating: ★ {c.adjusted_rating.toFixed(2)}
          </p>
        )}
        {c.trust_rating != null && (
          <p title="Weighted by how helpful reviewers found each review" className="text-slate-600 dark:text-slate-400">
            Trust rating: ★ {c.trust_rating.toFixed(2)}
          </p>
        )}
        {c.reviews_scanned != null && (
          <p className="text-xs text-slate-500 dark:text-slate-400">Trust rating from {c.reviews_scanned.toLocaleString()} reviews</p>
        )}
      </div>
      </div>
      <div id={detailsId} hidden={!showDetails} className="mt-3 space-y-2 border-t border-slate-200 pt-3 text-sm dark:border-slate-800">
        <p className="text-slate-600 dark:text-slate-400">
          Sold by <span className="font-medium">{c.source || 'Store unavailable'}</span>
        </p>
        {c.condition && <p className="capitalize text-slate-600 dark:text-slate-400">Condition: {c.condition}</p>}
        {c.link ? (
          <a href={c.link} target="_blank" rel="noopener noreferrer" className="inline-flex rounded border border-sky-700 px-3 py-1.5 font-medium text-sky-800 hover:bg-sky-50 dark:border-sky-400 dark:text-sky-300 dark:hover:bg-slate-800">
            Visit store
          </a>
        ) : (
          <p className="text-slate-500 dark:text-slate-400">Store link unavailable</p>
        )}
      </div>
      {!preview && (
        <button
          type="button"
          aria-expanded={expanded}
          aria-controls={detailsId}
          onClick={() => setExpanded((isExpanded) => !isExpanded)}
          className="mt-3 flex min-h-11 w-full items-center justify-between rounded border border-slate-300 px-3 text-sm font-medium text-slate-700 hover:bg-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-600 dark:border-slate-700 dark:text-slate-200 dark:hover:bg-slate-800 dark:focus-visible:ring-sky-400"
        >
          <span>{expanded ? 'Hide details' : 'Show details'}</span>
          <span aria-hidden="true" className={`transition-transform ${expanded ? 'rotate-180' : ''}`}>
            &#8964;
          </span>
        </button>
      )}
            {!preview && !compareMode && (
        <button
          type="button"
          aria-pressed={added}
          onClick={() => {
            if (added) {
              removeItem(c)
            } else {
              addItem(c)
            }
          }}
          title={added
            ? 'Remove from comparison'
            : 'Add to comparison'}
          className={`mt-2 flex w-full items-center
            justify-center gap-2 rounded-lg border
            px-3 py-1.5 text-xs font-medium
            transition-colors
            ${added
              ? 'border-emerald-300 bg-emerald-50 text-emerald-700 hover:bg-emerald-100 dark:border-emerald-800 dark:bg-emerald-950 dark:text-emerald-400'
              : 'border-sky-200 text-sky-700 hover:bg-sky-50 dark:border-sky-900 dark:text-sky-400 dark:hover:bg-sky-950'
            }`}
        >
          <svg
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
            className="h-4 w-4"
            aria-hidden="true"
          >
            {added ? (
              <path d="m5 12 4 4L19 6" />
            ) : (
              <>
                <rect x="3" y="4" width="7" height="16" rx="1" />
                <rect x="14" y="4" width="7" height="16" rx="1" />
              </>
            )}
          </svg>

          {added ? 'Added to compare' : 'Compare'}
        </button>
      )}
    </article>
  )
}
