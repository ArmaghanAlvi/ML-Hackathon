// Owner: Stream D · Roadmap: Stage 5e
// Purpose: plot C7-eligible USD products and re-rank best value with the weight slider.
import { useState } from 'react'
import type { Candidate, SearchResponse } from '../types/api'
import { topKLists, type RankInput } from '../lib/ranking'

const WIDTH = 640
const HEIGHT = 360
const MARGIN = { top: 24, right: 24, bottom: 56, left: 64 }

interface PlotCandidate {
  candidate: Candidate
  adjustedRating: number
}

function formatPrice(price: number): string {
  return new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' }).format(price)
}

export default function ValueScatter({ response }: { response: SearchResponse }) {
  const [weight, setWeight] = useState(0.5)
  const eligible = response.candidates.filter(
    (candidate) =>
      (response.mode === 'text' ||
        candidate.match_label === 'identical' ||
        candidate.match_label === 'similar') &&
      candidate.currency === 'USD' &&
      candidate.price != null &&
      candidate.price > 0 &&
      candidate.rating != null,
  )
  const rankInputs: RankInput[] = eligible.map((candidate) => ({
    id: candidate.id,
    price: candidate.price!,
    rating: candidate.rating!,
    review_count: candidate.review_count ?? null,
  }))
  const ranked = topKLists(rankInputs, weight)
  const candidatesById = new Map(eligible.map((candidate) => [candidate.id, candidate]))
  const plotCandidates: PlotCandidate[] = eligible.flatMap((candidate) => {
    const adjustedRating = ranked.adjusted_rating[candidate.id]
    if (adjustedRating == null || candidate.price == null || candidate.rating == null) return []

    return [{ candidate, adjustedRating }]
  })

  if (plotCandidates.length < 2) {
    return (
      <section className="rounded border border-slate-200 p-4 text-sm dark:border-slate-800">
        <p>At least two USD products with a price and rating are needed to show the value chart.</p>
      </section>
    )
  }

  const plotWidth = WIDTH - MARGIN.left - MARGIN.right
  const plotHeight = HEIGHT - MARGIN.top - MARGIN.bottom
  const prices = plotCandidates.map(({ candidate }) => candidate.price!)
  const ratings = plotCandidates.map(({ adjustedRating }) => adjustedRating)
  const minPrice = Math.min(...prices)
  const maxPrice = Math.max(...prices)
  const minRating = Math.min(...ratings)
  const maxRating = Math.max(...ratings)
  const x = (price: number) =>
    MARGIN.left + (maxPrice === minPrice ? 0.5 : (price - minPrice) / (maxPrice - minPrice)) * plotWidth
  const y = (rating: number) =>
    MARGIN.top + (1 - (maxRating === minRating ? 0.5 : (rating - minRating) / (maxRating - minRating))) * plotHeight
  const frontier = new Set(ranked.frontier)
  const bestValueTopThree = ranked.best_value
    .map((id) => candidatesById.get(id))
    .filter((candidate): candidate is Candidate => candidate !== undefined)

  return (
    <section className="space-y-4 rounded border border-slate-200 p-4 dark:border-slate-800">
      <div>
        <h2 className="font-semibold">Price vs. adjusted rating</h2>
        <p className="text-sm text-slate-600 dark:text-slate-400">
          Green markers are on the Pareto frontier.
        </p>
      </div>
      <div className="w-full overflow-x-auto">
        <svg
          viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
          role="img"
          aria-label="Scatter plot of USD product prices and adjusted ratings"
          className="mx-auto block w-full min-w-[360px] max-w-3xl"
        >
          <line
            x1={MARGIN.left}
            y1={MARGIN.top + plotHeight}
            x2={MARGIN.left + plotWidth}
            y2={MARGIN.top + plotHeight}
            stroke="currentColor"
          />
          <line
            x1={MARGIN.left}
            y1={MARGIN.top}
            x2={MARGIN.left}
            y2={MARGIN.top + plotHeight}
            stroke="currentColor"
          />
          <text x={MARGIN.left + plotWidth / 2} y={HEIGHT - 10} textAnchor="middle" className="fill-current text-xs">
            Price (USD)
          </text>
          <text
            x={18}
            y={MARGIN.top + plotHeight / 2}
            textAnchor="middle"
            transform={`rotate(-90 18 ${MARGIN.top + plotHeight / 2})`}
            className="fill-current text-xs"
          >
            Adjusted rating
          </text>
          <text x={MARGIN.left} y={HEIGHT - 34} textAnchor="start" className="fill-current text-xs">
            {formatPrice(minPrice)}
          </text>
          <text x={MARGIN.left + plotWidth} y={HEIGHT - 34} textAnchor="end" className="fill-current text-xs">
            {formatPrice(maxPrice)}
          </text>
          <text x={MARGIN.left - 8} y={MARGIN.top + 4} textAnchor="end" className="fill-current text-xs">
            {maxRating.toFixed(2)}
          </text>
          <text
            x={MARGIN.left - 8}
            y={MARGIN.top + plotHeight}
            textAnchor="end"
            dominantBaseline="ideographic"
            className="fill-current text-xs"
          >
            {minRating.toFixed(2)}
          </text>
          {plotCandidates.map(({ candidate, adjustedRating }) => (
            <g key={candidate.id}>
              <circle
                cx={x(candidate.price!)}
                cy={y(adjustedRating)}
                r={frontier.has(candidate.id) ? 8 : 6}
                fill={frontier.has(candidate.id) ? '#16a34a' : '#0284c7'}
                stroke={frontier.has(candidate.id) ? '#14532d' : '#0c4a6e'}
                strokeWidth={frontier.has(candidate.id) ? 2 : 1}
              >
                <title>
                  {candidate.title}: {formatPrice(candidate.price!)}; adjusted rating {adjustedRating.toFixed(2)}
                  {frontier.has(candidate.id) ? '; Pareto frontier' : ''}
                </title>
              </circle>
            </g>
          ))}
        </svg>
      </div>
      <label className="block space-y-1 text-sm">
        <span className="flex justify-between">
          <span>Best-value rating weight</span>
          <span>{weight.toFixed(2)}</span>
        </span>
        <input
          type="range"
          min="0"
          max="1"
          step="0.01"
          value={weight}
          onChange={(event) => setWeight(Number(event.currentTarget.value))}
          className="w-full"
        />
      </label>
      <div className="space-y-2">
        <h3 className="font-medium">Best value (top 3)</h3>
        {bestValueTopThree.length ? (
          <ol className="list-decimal space-y-1 pl-5 text-sm">
            {bestValueTopThree.map((candidate) => (
              <li key={candidate.id}>
                <span className="font-medium">{candidate.title}</span>
                {' · '}
                {formatPrice(candidate.price!)}
                {' · adjusted rating '}
                {ranked.adjusted_rating[candidate.id].toFixed(2)}
              </li>
            ))}
          </ol>
        ) : (
          <p className="text-sm text-slate-500">No rated products are available for ranking.</p>
        )}
      </div>
    </section>
  )
}
