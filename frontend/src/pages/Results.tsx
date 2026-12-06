// Owner: Stream D · Roadmap: Stage 5d
// Purpose: show the SearchResponse: pipeline animation, detections, top-3 tabs, cards, value scatter.
import { Link } from 'react-router-dom'
import { useState } from 'react'
import type { Dispatch, SetStateAction } from 'react'
import DetectionOverlay from '../components/DetectionOverlay'
import ImageInput, { type ImageInputValue } from '../components/ImageInput'
import PipelineAnimation from '../components/PipelineAnimation'
import ProductCard from '../components/ProductCard'
import TopThreeList from '../components/TopThreeList'
import ValueScatter from '../components/ValueScatter'
import { USE_MOCKS } from '../api/client'
import { mergeStandIns } from '../dev/mergeStandIns'
import type { DevCandidate, DevSearchResponse } from '../dev/types'
import type { Condition } from '../types/api'
import type { SearchResponse } from '../types/api'
import {
  DEFAULT_CANDIDATE_FILTERS,
  filterAndRankCandidates,
  getSellerOptions,
  hasConditionOptions,
  type CandidateFilters,
} from '../lib/filters'

interface SearchResult {
  response: SearchResponse
  imageSrc: string | null
}

interface Props {
  value: ImageInputValue
  onChange: Dispatch<SetStateAction<ImageInputValue>>
  onSearch: (value: ImageInputValue) => void
  result: SearchResult | null
  loading: boolean
  error: string | null
}

function parseNumber(value: string): number | null {
  if (value.trim() === '') return null
  const parsed = Number(value)
  return Number.isFinite(parsed) ? parsed : null
}

export default function Results({ value, onChange, onSearch, result, loading, error }: Props) {
  const [activeTab, setActiveTab] = useState<'items' | 'suggestions'>('items')
  const [selectedSuggestion, setSelectedSuggestion] = useState<number | null>(null)
  const [itemState, setItemState] = useState<{
    queryId: string | null
    filters: CandidateFilters
    visibleCount: number
  }>({
    queryId: null,
    filters: { ...DEFAULT_CANDIDATE_FILTERS },
    visibleCount: 10,
  })
  // Sample stand-ins (extra "none" products, suggestion chips) only in mock mode, never in live results.
  const response: DevSearchResponse | null = result
    ? USE_MOCKS
      ? result.response.mode === 'text' ? result.response : mergeStandIns(result.response)
      : result.response
    : null
  const queryId = response ? `${response.query_id}:${response.mode}` : null
  const currentItemState = itemState.queryId === queryId
    ? itemState
    : {
        queryId,
        filters: { ...DEFAULT_CANDIDATE_FILTERS },
        visibleCount: 10,
      }
  const { filters, visibleCount } = currentItemState
  const isTextMode = response?.mode === 'text'
  const imageSrc = result?.imageSrc ?? null
  const suggestions = response?.suggestions ?? []
  const sellerOptions = getSellerOptions(response?.candidates ?? [])
  const sellerGroups = sellerOptions.reduce<Record<string, typeof sellerOptions>>((groups, option) => {
    ;(groups[option.group] ??= []).push(option)
    return groups
  }, {})
  const filtered = response
    ? filterAndRankCandidates(response.candidates, filters)
    : null
  const filteredResponse: SearchResponse | null = response && filtered
    ? {
        ...response,
        candidates: filtered.candidates.map((candidate) => ({
          ...candidate,
          adjusted_rating: filtered.ranking.adjusted_rating[candidate.id] ?? null,
        })),
        top_cheapest: filtered.ranking.top_cheapest,
        top_rated: filtered.ranking.top_rated,
        best_value: filtered.ranking.best_value,
        frontier: filtered.ranking.frontier,
      }
    : null
  const filteredCandidates = filtered?.candidates ?? []
  const visibleCandidates = filteredCandidates.slice(0, visibleCount)
  const updateFilters = (changes: Partial<CandidateFilters>) => {
    setItemState((current) => {
      const currentFilters = current.queryId === queryId ? current.filters : DEFAULT_CANDIDATE_FILTERS
      return {
        queryId,
        filters: { ...currentFilters, ...changes },
        visibleCount: 10,
      }
    })
  }
  const selectedSuggestionData =
    selectedSuggestion == null ? undefined : suggestions[selectedSuggestion]
  const candidatesById = new Map(response?.candidates.map((candidate) => [candidate.id, candidate]) ?? [])
  const suggestedCandidates =
    selectedSuggestionData?.candidate_ids
      .map((id) => candidatesById.get(id))
      .filter((candidate): candidate is DevCandidate => candidate !== undefined) ?? []

  return (
    <div className="space-y-6">
      <ImageInput value={value} onChange={onChange} onSubmit={onSearch} compact />
      {loading && (
        <p role="status" className="text-sm text-sky-700 dark:text-sky-300">
          {response ? 'Searching… Previous results remain visible.' : 'Searching…'}
        </p>
      )}
      {error && <p className="text-sm text-red-600">{error}</p>}
      {response ? (
        <>
          {isTextMode && (
            <p className="text-sm font-medium text-amber-800 dark:text-amber-300">
              Text search, not visually verified
            </p>
          )}
          <PipelineAnimation timings={response.timings_ms} cached={response.cached} />
          {!isTextMode && (
            <DetectionOverlay
              imageSrc={imageSrc}
              detections={response.detections}
              selected={value.request.box ?? null}
              onSelectionChange={(box) =>
                onChange((current) => ({ ...current, request: { ...current.request, box } }))
              }
            />
          )}
          {filteredResponse && <TopThreeList response={filteredResponse} />}
          <section className="space-y-4">
            <div role="tablist" aria-label="Product results" className="flex gap-2 border-b border-slate-200 dark:border-slate-800">
              <button
                type="button"
                role="tab"
                aria-selected={activeTab === 'items'}
                onClick={() => setActiveTab('items')}
                className={`border-b-2 px-3 py-2 text-sm font-medium ${
                  activeTab === 'items'
                    ? 'border-sky-600 text-sky-700 dark:text-sky-400'
                    : 'border-transparent text-slate-600 dark:text-slate-400'
                }`}
              >
                Items
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={activeTab === 'suggestions'}
                onClick={() => setActiveTab('suggestions')}
                className={`border-b-2 px-3 py-2 text-sm font-medium ${
                  activeTab === 'suggestions'
                    ? 'border-sky-600 text-sky-700 dark:text-sky-400'
                    : 'border-transparent text-slate-600 dark:text-slate-400'
                }`}
              >
                Suggestions
              </button>
            </div>
            {activeTab === 'items' ? (
              <div role="tabpanel" className="space-y-4">
                <details className="rounded border border-slate-200 dark:border-slate-800">
                  <summary className="cursor-pointer px-4 py-3 text-sm font-semibold">
                    Filter and sort
                  </summary>
                  <div className="grid grid-cols-1 gap-4 border-t border-slate-200 p-4 sm:grid-cols-2 lg:grid-cols-3 dark:border-slate-800">
                    <label className="space-y-1 text-sm">
                      <span className="block font-medium">Sort by</span>
                      <select
                        value={filters.sortBy}
                        onChange={(event) => updateFilters({ sortBy: event.currentTarget.value as CandidateFilters['sortBy'] })}
                        className="w-full rounded border border-slate-300 bg-white px-3 py-2 dark:border-slate-700 dark:bg-slate-900"
                      >
                        <option value="price">Price: low to high</option>
                        <option value="adjusted_rating">Adjusted rating: high to low</option>
                        {!isTextMode && <option value="match_score">Match score: high to low</option>}
                      </select>
                    </label>
                    <label className="space-y-1 text-sm">
                      <span className="block font-medium">Seller</span>
                      <select
                        value={filters.seller ?? ''}
                        onChange={(event) => updateFilters({ seller: event.currentTarget.value || null })}
                        className="w-full rounded border border-slate-300 bg-white px-3 py-2 dark:border-slate-700 dark:bg-slate-900"
                      >
                        <option value="">All sellers</option>
                        {Object.entries(sellerGroups).map(([group, options]) => (
                          <optgroup key={group} label={group}>
                            {options.map((option) => (
                              <option key={option.value} value={option.value}>{option.label}</option>
                            ))}
                          </optgroup>
                        ))}
                      </select>
                    </label>
                    <fieldset className="space-y-1 text-sm">
                      <legend className="font-medium">Price range</legend>
                      <div className="flex gap-2">
                        <label className="min-w-0 flex-1">
                          <span className="sr-only">Minimum price</span>
                          <input
                            type="number"
                            min="0"
                            step="0.01"
                            placeholder="Min"
                            value={filters.minPrice ?? ''}
                            onChange={(event) => updateFilters({ minPrice: parseNumber(event.currentTarget.value) })}
                            className="w-full rounded border border-slate-300 bg-white px-3 py-2 dark:border-slate-700 dark:bg-slate-900"
                          />
                        </label>
                        <label className="min-w-0 flex-1">
                          <span className="sr-only">Maximum price</span>
                          <input
                            type="number"
                            min="0"
                            step="0.01"
                            placeholder="Max"
                            value={filters.maxPrice ?? ''}
                            onChange={(event) => updateFilters({ maxPrice: parseNumber(event.currentTarget.value) })}
                            className="w-full rounded border border-slate-300 bg-white px-3 py-2 dark:border-slate-700 dark:bg-slate-900"
                          />
                        </label>
                      </div>
                    </fieldset>
                    <label className="space-y-1 text-sm">
                      <span className="block font-medium">Minimum rating</span>
                      <input
                        type="number"
                        min="0"
                        max="5"
                        step="0.1"
                        placeholder="Any rating"
                        value={filters.minRating ?? ''}
                        onChange={(event) => updateFilters({ minRating: parseNumber(event.currentTarget.value) })}
                        className="w-full rounded border border-slate-300 bg-white px-3 py-2 dark:border-slate-700 dark:bg-slate-900"
                      />
                    </label>
                    <label className="space-y-1 text-sm">
                      <span className="block font-medium">Minimum review count</span>
                      <input
                        type="number"
                        min="0"
                        step="1"
                        placeholder="Any count"
                        value={filters.minReviewCount ?? ''}
                        onChange={(event) => updateFilters({ minReviewCount: parseNumber(event.currentTarget.value) })}
                        className="w-full rounded border border-slate-300 bg-white px-3 py-2 dark:border-slate-700 dark:bg-slate-900"
                      />
                    </label>
                    {response && hasConditionOptions(response.candidates) && (
                      <label className="space-y-1 text-sm">
                        <span className="block font-medium">Condition</span>
                        <select
                          value={filters.condition ?? ''}
                          onChange={(event) => updateFilters({ condition: (event.currentTarget.value || null) as Condition | null })}
                          className="w-full rounded border border-slate-300 bg-white px-3 py-2 dark:border-slate-700 dark:bg-slate-900"
                        >
                          <option value="">All conditions</option>
                          {(['new', 'used', 'refurbished'] as const)
                            .filter((condition) => response.candidates.some((candidate) => candidate.condition === condition))
                            .map((condition) => <option key={condition} value={condition}>{condition}</option>)}
                        </select>
                      </label>
                    )}
                    {!isTextMode && (
                      <label className="flex items-center gap-2 self-end pb-2 text-sm">
                        <input
                          type="checkbox"
                          checked={filters.identicalOnly}
                          onChange={(event) => updateFilters({ identicalOnly: event.currentTarget.checked })}
                          className="h-4 w-4"
                        />
                        <span>Identical items only</span>
                      </label>
                    )}
                    <button
                      type="button"
                      onClick={() => updateFilters({ ...DEFAULT_CANDIDATE_FILTERS })}
                      className="self-end justify-self-start pb-2 text-sm font-medium text-sky-700 underline dark:text-sky-400"
                    >
                      Clear filters
                    </button>
                  </div>
                </details>
                <p className="text-sm text-slate-600 dark:text-slate-400">
                  Showing {visibleCandidates.length} of {filteredCandidates.length} items
                </p>
                {visibleCandidates.length === 0 ? (
                  <p className="text-sm text-slate-500">No items match these filters.</p>
                ) : (
                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
                    {visibleCandidates.map((candidate) => <ProductCard key={candidate.id} candidate={candidate} />)}
                  </div>
                )}
                {visibleCandidates.length < filteredCandidates.length && (
                  <button
                    type="button"
                    onClick={() => setItemState((current) => ({
                      ...currentItemState,
                      visibleCount: (current.queryId === queryId ? current.visibleCount : 10) + 10,
                    }))}
                    className="rounded border border-slate-300 px-4 py-2 text-sm font-medium hover:bg-slate-100 dark:border-slate-700 dark:hover:bg-slate-800"
                  >
                    Show more
                  </button>
                )}
              </div>
            ) : (
              <div role="tabpanel" className="space-y-4">
                {suggestions.length === 0 ? (
                  <p className="text-sm text-slate-500">No suggestions available yet.</p>
                ) : (
                  <div className="flex flex-wrap gap-2">
                    {suggestions.map((suggestion, index) => (
                    <div key={`${suggestion.keyword}-${index}`} className="flex items-center gap-1">
                      <button
                        type="button"
                        aria-pressed={selectedSuggestion === index}
                        onClick={() => setSelectedSuggestion(index)}
                        className={`rounded-full border px-3 py-1.5 text-sm ${
                          selectedSuggestion === index
                            ? 'border-sky-600 bg-sky-100 text-sky-900 dark:bg-sky-950 dark:text-sky-200'
                            : 'border-slate-300 bg-white dark:border-slate-700 dark:bg-slate-900'
                        }`}
                      >
                        {suggestion.keyword}
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          const existingText = value.request.text?.trim()
                          const text = [existingText, suggestion.keyword].filter(Boolean).join(' ')
                          onSearch({
                            ...value,
                            request: { ...value.request, text },
                          })
                        }}
                        className="rounded px-2 py-1.5 text-xs text-sky-700 underline dark:text-sky-400"
                      >
                        Search
                      </button>
                    </div>
                    ))}
                  </div>
                )}
                {suggestions.length === 0 ? null : selectedSuggestion == null ? (
                  <p className="text-sm text-slate-500">Choose a suggestion to see matching products.</p>
                ) : !selectedSuggestionData ? (
                  <p className="text-sm text-slate-500">Choose a suggestion to see matching products.</p>
                ) : suggestedCandidates.length ? (
                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
                    {suggestedCandidates.map((candidate) => (
                      <ProductCard key={candidate.id} candidate={candidate} />
                    ))}
                  </div>
                ) : (
                  <p className="text-sm text-slate-500">No products for this suggestion.</p>
                )}
              </div>
            )}
          </section>
          {filteredResponse && <ValueScatter response={filteredResponse} />}
        </>
      ) : (
        <p>
          {loading ? 'Your search is in progress.' : 'No results yet. '}
          {!loading && (
            <>
              <Link to="/" className="underline">
                Start a search
              </Link>
            </>
          )}
        </p>
      )}
    </div>
  )
}
