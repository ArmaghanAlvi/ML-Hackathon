// Owner: Stream D · Roadmap: Stage 5e
// Purpose: plot C7-eligible USD products and re-rank best value with the weight slider.
import { useEffect, useRef, useState } from 'react'
import type { Candidate, SearchResponse } from '../types/api'
import { topKLists, type RankInput } from '../lib/ranking'
import { topPlotCandidates } from '../lib/plotCandidates'
import { togglePinnedCandidateId } from '../lib/pinnedPoints'
import ProductCard from './ProductCard'

const WIDTH = 640
const HEIGHT = 360
const MARGIN = { top: 24, right: 24, bottom: 56, left: 64 }

interface PlotCandidate {
  candidate: Candidate
  adjustedRating: number
}

interface TooltipState {
  candidate: Candidate
  left: number
  top: number
}

interface Props {
  response: SearchResponse
  weight: number
  onWeightChange: (weight: number) => void
}

function formatPrice(price: number): string {
  return new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' }).format(price)
}

export default function ValueScatter({ response, weight, onWeightChange }: Props) {
  const [tooltip, setTooltip] = useState<TooltipState | null>(null)
  const [pinnedIds, setPinnedIds] = useState<string[]>([])
  const plotRef = useRef<HTMLDivElement>(null)
  const pinnedPanelRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (pinnedIds.length === 0) return

    function handlePointerDown(event: PointerEvent) {
      const target = event.target
      if (!(target instanceof Node)) return
      if (plotRef.current?.contains(target) || pinnedPanelRef.current?.contains(target)) return
      setPinnedIds([])
    }

    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape') setPinnedIds([])
    }

    document.addEventListener('pointerdown', handlePointerDown)
    document.addEventListener('keydown', handleKeyDown)
    return () => {
      document.removeEventListener('pointerdown', handlePointerDown)
      document.removeEventListener('keydown', handleKeyDown)
    }
  }, [pinnedIds.length])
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
  const plotCandidates: PlotCandidate[] = eligible.flatMap((candidate) => {
    const adjustedRating = ranked.adjusted_rating[candidate.id]
    if (adjustedRating == null || candidate.price == null || candidate.rating == null) return []

    return [{ candidate, adjustedRating }]
  })
  const graphCandidates = topPlotCandidates(plotCandidates)

  if (graphCandidates.length < 2) {
    return (
      <section className="rounded border border-slate-200 p-4 text-sm dark:border-slate-800">
        <p>At least two USD products with a price and rating are needed to show the value chart.</p>
      </section>
    )
  }

  const plotWidth = WIDTH - MARGIN.left - MARGIN.right
  const plotHeight = HEIGHT - MARGIN.top - MARGIN.bottom
  const prices = graphCandidates.map(({ candidate }) => candidate.price!)
  const ratings = graphCandidates.map(({ adjustedRating }) => adjustedRating)
  const minPrice = Math.min(...prices)
  const maxPrice = Math.max(...prices)
  const minRating = Math.min(...ratings)
  const maxRating = Math.max(...ratings)
  const x = (price: number) =>
    MARGIN.left + (maxPrice === minPrice ? 0.5 : (price - minPrice) / (maxPrice - minPrice)) * plotWidth
  const y = (rating: number) =>
    MARGIN.top + (1 - (maxRating === minRating ? 0.5 : (rating - minRating) / (maxRating - minRating))) * plotHeight
  const frontier = new Set(ranked.frontier)
  const pinnedCandidates = pinnedIds
    .map((id) => graphCandidates.find(({ candidate }) => candidate.id === id)?.candidate)
    .filter((candidate): candidate is Candidate => candidate !== undefined)

  function showTooltip(candidate: Candidate, x: number, y: number) {
    const gap = 16
    const margin = 8
    const width = Math.min(320, window.innerWidth - margin * 2)
    const height = Math.min(288, window.innerHeight - margin * 2)
    const left = x + gap + width <= window.innerWidth - margin
      ? x + gap
      : x - gap - width
    const top = y + gap + height <= window.innerHeight - margin
      ? y + gap
      : y - gap - height
    setTooltip({
      candidate,
      left: Math.max(margin, Math.min(left, window.innerWidth - width - margin)),
      top: Math.max(margin, Math.min(top, window.innerHeight - height - margin)),
    })
  }

  function togglePinned(candidate: Candidate) {
    const alreadyPinned = pinnedIds.includes(candidate.id)
    setPinnedIds((current) => togglePinnedCandidateId(current, candidate.id))
    if (alreadyPinned || tooltip?.candidate.id === candidate.id) setTooltip(null)
  }

  return (
    <section className="space-y-4 rounded border border-slate-200 p-4 dark:border-slate-800">
      <div>
        <h2 className="font-semibold">Price vs. adjusted rating</h2>
        <p className="text-sm text-slate-600 dark:text-slate-400">
          Green markers are on the Pareto frontier.
        </p>
        {graphCandidates.length < plotCandidates.length && (
          <p className="mt-1 text-xs text-slate-600 dark:text-slate-400">
            Showing top {graphCandidates.length} of {plotCandidates.length}
          </p>
        )}
      </div>
      <div ref={plotRef} className="w-full overflow-x-auto">
        <svg
          viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
          role="group"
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
          {graphCandidates.map(({ candidate, adjustedRating }) => (
            <g key={candidate.id}>
              <circle
                cx={x(candidate.price!)}
                cy={y(adjustedRating)}
                r={pinnedIds.includes(candidate.id) ? 10 : frontier.has(candidate.id) ? 8 : 6}
                fill={frontier.has(candidate.id) ? '#16a34a' : '#0284c7'}
                stroke={pinnedIds.includes(candidate.id) ? '#d97706' : frontier.has(candidate.id) ? '#14532d' : '#0c4a6e'}
                strokeWidth={pinnedIds.includes(candidate.id) ? 4 : frontier.has(candidate.id) ? 2 : 1}
                tabIndex={0}
                role="button"
                aria-pressed={pinnedIds.includes(candidate.id)}
                aria-label={`${candidate.title}, ${formatPrice(candidate.price!)}; adjusted rating ${adjustedRating.toFixed(2)}`}
                onPointerEnter={(event) => {
                  if (event.pointerType === 'mouse' && !pinnedIds.includes(candidate.id)) {
                    showTooltip(candidate, event.clientX, event.clientY)
                  }
                }}
                onPointerMove={(event) => {
                  if (event.pointerType === 'mouse' && !pinnedIds.includes(candidate.id)) {
                    showTooltip(candidate, event.clientX, event.clientY)
                  }
                }}
                onPointerLeave={() => {
                  if (!pinnedIds.includes(candidate.id)) setTooltip(null)
                }}
                onClick={() => togglePinned(candidate)}
                onKeyDown={(event) => {
                  if (event.key === 'Enter' || event.key === ' ') {
                    event.preventDefault()
                    togglePinned(candidate)
                  }
                }}
                onFocus={(event) => {
                  if (pinnedIds.includes(candidate.id)) return
                  const rect = event.currentTarget.getBoundingClientRect()
                  showTooltip(candidate, rect.left + rect.width / 2, rect.top + rect.height / 2)
                }}
                onBlur={() => {
                  if (!pinnedIds.includes(candidate.id)) setTooltip(null)
                }}
                className="cursor-pointer outline-none focus-visible:stroke-slate-950 focus-visible:stroke-[3px] dark:focus-visible:stroke-white"
              >
              </circle>
            </g>
          ))}
        </svg>
      </div>
      {pinnedCandidates.length > 0 && (
        <div ref={pinnedPanelRef} className="space-y-3">
          <div className="flex items-center justify-between gap-3">
            <h3 className="font-medium">Pinned products</h3>
            <button
              type="button"
              onClick={() => setPinnedIds([])}
              className="min-h-11 rounded px-3 text-sm font-medium text-sky-700 underline hover:bg-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-600 dark:text-sky-300 dark:hover:bg-slate-800 dark:focus-visible:ring-sky-400"
            >
              Clear
            </button>
          </div>
          <div className="flex flex-wrap items-start gap-3">
            {pinnedCandidates.map((candidate) => (
              <div key={candidate.id} className="min-w-0 flex-1 sm:max-w-sm">
                <div className="flex justify-end">
                  <button
                    type="button"
                    aria-label={`Unpin ${candidate.title}`}
                    onClick={() => setPinnedIds((current) => current.filter((id) => id !== candidate.id))}
                    className="min-h-11 min-w-11 rounded text-lg text-slate-600 hover:bg-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-600 dark:text-slate-300 dark:hover:bg-slate-800 dark:focus-visible:ring-sky-400"
                  >
                    ×
                  </button>
                </div>
                <ProductCard candidate={candidate} />
              </div>
            ))}
          </div>
        </div>
      )}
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
          onChange={(event) => onWeightChange(Number(event.currentTarget.value))}
          className="w-full"
        />
      </label>
      {tooltip && (
        <div
          className="pointer-events-none fixed z-[100] max-h-72 w-[min(20rem,calc(100vw-1rem))] overflow-y-auto shadow-xl"
          style={{ left: tooltip.left, top: tooltip.top }}
          inert
          aria-hidden="true"
        >
          <ProductCard candidate={tooltip.candidate} preview />
        </div>
      )}
    </section>
  )
}
