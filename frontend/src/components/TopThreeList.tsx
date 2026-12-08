// Owner: Stream D · Roadmap: Stage 5d
// Purpose: compact, clickable rows for the response's three ranked lists.
import type { Candidate } from '../types/api'
import type { SearchResponse } from '../types/api'

const PICKS = [
  { key: 'top_cheapest', label: 'Cheapest' },
  { key: 'top_rated', label: 'Top rated' },
  { key: 'best_value', label: 'Best value' },
] as const

const ACCENTS: Record<(typeof PICKS)[number]['key'], string> = {
  top_cheapest: 'text-emerald-700 dark:text-emerald-300',
  top_rated: 'text-amber-700 dark:text-amber-300',
  best_value: 'text-sky-700 dark:text-sky-300',
}

type PickKey = (typeof PICKS)[number]['key']

interface Props {
  response: SearchResponse
  onSelectItem: (candidateId: string) => void
  pickKeys?: PickKey[]
  title?: string
  splitColumns?: boolean
}

function formatPrice(candidate: Candidate): string {
  if (candidate.price == null) return 'No price'
  try {
    return new Intl.NumberFormat('en-US', { style: 'currency', currency: candidate.currency }).format(candidate.price)
  } catch {
    return `${candidate.price.toFixed(2)} ${candidate.currency || ''}`.trim()
  }
}

export default function TopThreeList({
  response,
  onSelectItem,
  pickKeys = PICKS.map((pick) => pick.key),
  title,
  splitColumns = false,
}: Props) {
  const byId = new Map(response.candidates.map((c) => [c.id, c]))
  const picks = PICKS.filter((pick) => pickKeys.includes(pick.key)).map((pick) => ({
    ...pick,
    items: response[pick.key]
      .map((id) => byId.get(id))
      .filter((candidate) => candidate !== undefined),
  })).filter((pick) => pick.items.length > 0)

  return (
    <section className="min-w-0 space-y-3">
      {title && <h2 className="font-semibold">{title}</h2>}
      <div className={splitColumns ? 'grid grid-cols-1 gap-4 md:grid-cols-2' : 'space-y-2'}>
        {picks.map((pick, index) => (
          <section
            key={pick.key}
            className={`min-w-0 space-y-1 border-b border-slate-200 pb-2 dark:border-slate-800 ${
              splitColumns
                ? index === 0
                  ? 'md:border-b-0 md:border-r md:pr-4'
                  : 'md:border-b-0 md:pl-4'
                : 'last:border-b-0'
            }`}
          >
            <h3 className={`flex items-center gap-2 text-sm font-semibold ${ACCENTS[pick.key]}`}>
              <span aria-hidden="true" className="text-xs">●</span>
              {pick.label}
            </h3>
            <ol className="space-y-1">
              {pick.items.map((candidate, index) => (
                <li key={candidate.id}>
                  <button
                    type="button"
                    aria-label={`Go to ${candidate.title || 'Untitled product'} in the item list`}
                    onClick={() => onSelectItem(candidate.id)}
                    className="flex min-h-11 w-full min-w-0 items-center gap-3 rounded px-2 text-left text-sm hover:bg-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-600 dark:hover:bg-slate-800 dark:focus-visible:ring-sky-400"
                  >
                    <span className="w-5 flex-none text-right text-xs text-slate-500 dark:text-slate-400">{index + 1}</span>
                    <span className="min-w-0 flex-1 truncate" title={candidate.title}>
                      {candidate.title || 'Untitled product'}
                    </span>
                    <span className="flex-none font-medium">{formatPrice(candidate)}</span>
                    <span className="w-20 flex-none text-right text-slate-600 dark:text-slate-300">
                      {candidate.rating == null ? 'No rating' : `★ ${candidate.rating.toFixed(1)}`}
                    </span>
                  </button>
                </li>
              ))}
            </ol>
          </section>
        ))}
      </div>
    </section>
  )
}
