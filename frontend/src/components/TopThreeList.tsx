// Owner: Stream D · Roadmap: Stage 5d
// Purpose: compact, clickable rows for the response's three ranked lists.
import type { SearchResponse } from '../types/api'
import CompactItemRow from './CompactItemRow'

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
                  <CompactItemRow candidate={candidate} onSelect={onSelectItem} position={index + 1} />
                </li>
              ))}
            </ol>
          </section>
        ))}
      </div>
    </section>
  )
}
