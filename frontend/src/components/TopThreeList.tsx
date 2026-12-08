// Owner: Stream D · Roadmap: Stage 5d
// Purpose: show the three ranked product lists from the response.
import type { SearchResponse } from '../types/api'
import ProductCard from './ProductCard'

const PICKS = [
  { key: 'top_cheapest', label: 'Cheapest' },
  { key: 'top_rated', label: 'Top rated' },
  { key: 'best_value', label: 'Best value' },
] as const

export default function TopThreeList({ response }: { response: SearchResponse }) {
  const byId = new Map(response.candidates.map((c) => [c.id, c]))
  const picks = PICKS.map((pick) => ({
    ...pick,
    items: response[pick.key]
      .map((id) => byId.get(id))
      .filter((candidate) => candidate !== undefined),
  })).filter((pick) => pick.items.length > 0)

  return (
    <section className="space-y-3">
      <h2 className="font-semibold">Top picks</h2>
      <div className="grid grid-cols-1 items-start gap-4 md:grid-cols-3">
        {picks.map((pick) => (
          <section key={pick.key} className="min-w-0 space-y-3">
            <h3 className="font-medium">{pick.label}</h3>
            <div className="space-y-3">
              {pick.items.map((candidate) => (
                <ProductCard key={candidate.id} candidate={candidate} />
              ))}
            </div>
          </section>
        ))}
      </div>
    </section>
  )
}
