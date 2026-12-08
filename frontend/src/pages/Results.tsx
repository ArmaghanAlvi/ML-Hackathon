// Owner: Stream D · Roadmap: Stage 5d
// Purpose: show the SearchResponse: pipeline animation, detections, top-3 tabs, cards, value scatter.
import { Link } from 'react-router-dom'
import { useEffect, useRef, useState } from 'react'
import type { Dispatch, SetStateAction } from 'react'
import DetectionOverlay from '../components/DetectionOverlay'
import ImageInput, { type ImageInputValue } from '../components/ImageInput'
import PipelineAnimation from '../components/PipelineAnimation'
import ProductCard from '../components/ProductCard'
import Pagination from '../components/Pagination'
import TopThreeList from '../components/TopThreeList'
import ValueScatter from '../components/ValueScatter'
import { USE_MOCKS } from '../api/client'
import { mergeStandIns } from '../dev/mergeStandIns'
import type { DevCandidate, DevSearchResponse } from '../dev/types'
import type { SearchResponse } from '../types/api'
import {
  DEFAULT_CANDIDATE_FILTERS,
  filterAndRankCandidates,
  formatNumericBound,
  getCandidateFilterBounds,
  getConditionOptions,
  getSellerOptions,
  hasConditionOptions,
  validateNumericFilterInput,
  type CandidateFilterBounds,
  type CandidateFilters,
  type NumericFilterKey,
} from '../lib/filters'
import { PAGE_SIZE, getPaginationState } from '../lib/pagination'
import { searchCandidates } from '../lib/search'
import { useToast } from '../components/Toast'
import SearchInsights from '../components/SearchInsights'
import MobileDock from '../components/MobileDock'

interface SearchResult {
  response: SearchResponse
  imageSrc: string | null
}

function itemCardId(candidateId: string): string {
  return `item-${encodeURIComponent(candidateId)}`
}

interface Props {
  value: ImageInputValue
  onChange: Dispatch<SetStateAction<ImageInputValue>>
  onSearch: (value: ImageInputValue) => void
  result: SearchResult | null
  loading: boolean
  error: string | null
}

interface NumericInputDraft {
  value: string
  error: string | null
  hadError: boolean
}

interface ActiveFilterChip {
  key: string
  label: string
  onRemove: () => void
}

type NumericInputDrafts = Record<NumericFilterKey, NumericInputDraft>

interface ItemState {
  result: SearchResult | null
  filters: CandidateFilters
  page: number
  searchInput: string
  searchQuery: string
  numericInputs: NumericInputDrafts
  /** Whether the collapsed "Other results" section is open (opened automatically when jumping to one). */
  otherResultsOpen: boolean
}

const NUMERIC_FIELDS: Record<NumericFilterKey, {
  otherField: NumericFilterKey
  boundsKey: keyof CandidateFilterBounds
}> = {
  minPrice: { otherField: 'maxPrice', boundsKey: 'price' },
  maxPrice: { otherField: 'minPrice', boundsKey: 'price' },
  minRating: { otherField: 'maxRating', boundsKey: 'rating' },
  maxRating: { otherField: 'minRating', boundsKey: 'rating' },
  minReviewCount: { otherField: 'maxReviewCount', boundsKey: 'reviewCount' },
  maxReviewCount: { otherField: 'minReviewCount', boundsKey: 'reviewCount' },
}

const NUMERIC_RANGES = [
  { label: 'Price', boundsKey: 'price', minField: 'minPrice', maxField: 'maxPrice', inputMode: 'decimal', step: '0.01' },
  { label: 'Rating', boundsKey: 'rating', minField: 'minRating', maxField: 'maxRating', inputMode: 'decimal', step: '0.1' },
  { label: 'Review count', boundsKey: 'reviewCount', minField: 'minReviewCount', maxField: 'maxReviewCount', inputMode: 'numeric', step: '1' },
] as const

function createItemState(result: SearchResult | null): ItemState {
  const emptyInput = (): NumericInputDraft => ({ value: '', error: null, hadError: false })
  const conditions = getConditionOptions(result?.response.candidates ?? [])
  return {
    result,
    filters: { ...DEFAULT_CANDIDATE_FILTERS, condition: conditions },
    page: 1,
    searchInput: '',
    searchQuery: '',
    otherResultsOpen: false,
    numericInputs: {
      minPrice: emptyInput(),
      maxPrice: emptyInput(),
      minRating: emptyInput(),
      maxRating: emptyInput(),
      minReviewCount: emptyInput(),
      maxReviewCount: emptyInput(),
    },
  }
}

export default function Results({ value, onChange, onSearch, result, loading, error }: Props) {
  const showToast = useToast()
  const [activeTab, setActiveTab] = useState<'items' | 'suggestions'>('items')
  const [selectedSuggestion, setSelectedSuggestion] = useState<number | null>(null)
  const [bestValueWeight, setBestValueWeight] = useState(0.5)
  const [highlightedCandidateId, setHighlightedCandidateId] = useState<string | null>(null)
  const searchTimer = useRef<number | null>(null)
  const itemListRef = useRef<HTMLDivElement>(null)
  const [itemState, setItemState] = useState<ItemState>(() => createItemState(null))
  // Sample stand-ins (extra "none" products, suggestion chips) only in mock mode, never in live results.
  const response: DevSearchResponse | null = result
    ? USE_MOCKS
      ? result.response.mode === 'text' ? result.response : mergeStandIns(result.response)
      : result.response
    : null
  const currentItemState = itemState.result === result
    ? itemState
    : createItemState(result)
  const { filters, page, searchInput, searchQuery, numericInputs, otherResultsOpen } = currentItemState
  const isTextMode = response?.mode === 'text'
  const imageSrc = result?.imageSrc ?? null
  const suggestions = response?.suggestions ?? []
  // Suggestions are sample data until real ones exist: hide the tab in live mode when it would be empty.
  const showSuggestionsTab = USE_MOCKS || suggestions.length > 0
  const currentTab = showSuggestionsTab ? activeTab : 'items'
  const filterBounds = getCandidateFilterBounds(response?.candidates ?? [])
  const sellerOptions = getSellerOptions(response?.candidates ?? [])
  const conditionOptions = getConditionOptions(response?.candidates ?? [])
  const filtered = response
    ? filterAndRankCandidates(response.candidates, filters, bestValueWeight)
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
  const filteredCandidates = filteredResponse?.candidates ?? []
  const matchingCandidates = searchCandidates(filteredCandidates, searchQuery, filters.sortBy)
  const pagination = getPaginationState(matchingCandidates.length, page)
  const visibleCandidates = matchingCandidates.slice(pagination.startIndex, pagination.endIndex)
  const visibleOtherCandidates = visibleCandidates.filter((candidate) => candidate.match_label === 'none')
  const otherResultCount = matchingCandidates.filter((candidate) => candidate.match_label === 'none').length
  const visibleMainCandidates = visibleCandidates.filter((candidate) => candidate.match_label !== 'none')
  // Jump from a compact row (top picks, pinned graph points) to the full item card: clear the item
  // search, go to the page that holds the card, open "Other results" if the card is in there, then the
  // effect below scrolls to it and highlights it.
  const selectTopPick = (candidateId: string) => {
    const candidateIndex = filteredCandidates.findIndex((candidate) => candidate.id === candidateId)
    if (candidateIndex < 0) return
    const isOtherResult = filteredCandidates[candidateIndex].match_label === 'none'

    if (searchTimer.current != null) {
      window.clearTimeout(searchTimer.current)
      searchTimer.current = null
    }
    setActiveTab('items')
    setItemState((current) => {
      const currentState = current.result === result ? current : createItemState(result)
      return {
        ...currentState,
        page: getPaginationState(filteredCandidates.length, Math.floor(candidateIndex / PAGE_SIZE) + 1).page,
        searchInput: '',
        searchQuery: '',
        otherResultsOpen: currentState.otherResultsOpen || isOtherResult,
      }
    })
    // Re-trigger the scroll even if the same card is selected twice in a row.
    setHighlightedCandidateId(null)
    window.requestAnimationFrame(() => setHighlightedCandidateId(candidateId))
  }
  useEffect(() => {
    if (!highlightedCandidateId || currentTab !== 'items') return
    const frame = window.requestAnimationFrame(() => {
      document.getElementById(itemCardId(highlightedCandidateId))?.scrollIntoView({
        behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth',
        block: 'center',
      })
    })
    const timer = window.setTimeout(() => {
      setHighlightedCandidateId((current) => current === highlightedCandidateId ? null : current)
    }, 2000)
    return () => {
      window.cancelAnimationFrame(frame)
      window.clearTimeout(timer)
    }
  }, [currentTab, highlightedCandidateId, page])

  useEffect(() => () => {
    if (searchTimer.current != null) window.clearTimeout(searchTimer.current)
  }, [])

  const updateSearchInput = (input: string) => {
    setItemState((current) => {
      const currentState = current.result === result ? current : createItemState(result)
      return { ...currentState, searchInput: input, page: 1 }
    })
    if (searchTimer.current != null) window.clearTimeout(searchTimer.current)
    searchTimer.current = window.setTimeout(() => {
      setItemState((current) => {
        if (current.result !== result) return current
        return { ...current, searchQuery: input.trim(), page: 1 }
      })
      searchTimer.current = null
    }, 250)
  }

  const commitSearchInput = () => {
    if (searchTimer.current != null) window.clearTimeout(searchTimer.current)
    setItemState((current) => {
      const currentState = current.result === result ? current : createItemState(result)
      return { ...currentState, searchQuery: currentState.searchInput.trim(), page: 1 }
    })
    searchTimer.current = null
  }

  const clearSearch = () => {
    if (searchTimer.current != null) window.clearTimeout(searchTimer.current)
    setItemState((current) => {
      const currentState = current.result === result ? current : createItemState(result)
      return { ...currentState, searchInput: '', searchQuery: '', page: 1 }
    })
    searchTimer.current = null
  }
  const changePage = (nextPage: number, scrollToList = false) => {
    setItemState((current) => {
      const currentState = current.result === result ? current : createItemState(result)
      return { ...currentState, page: nextPage }
    })
    if (scrollToList) {
      window.requestAnimationFrame(() => {
        itemListRef.current?.scrollIntoView({
          behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth',
          block: 'start',
        })
      })
    }
  }
const clearFilters = () => {
  setItemState((current) => {
    const currentState = current.result === result
      ? current
      : createItemState(result)

    const defaults = createItemState(result)

    return {
      ...defaults,
      searchInput: currentState.searchInput,
      searchQuery: currentState.searchQuery,
    }
  })

  showToast('All filters cleared.', 'info')
}
  const updateFilters = (changes: Partial<CandidateFilters>) => {
    setItemState((current) => {
      const currentState = current.result === result ? current : createItemState(result)
      return {
        ...currentState,
        filters: { ...currentState.filters, ...changes },
        page: 1,
      }
    })
  }
  const filterChips: ActiveFilterChip[] = []
  for (const seller of filters.sellers) {
    const option = sellerOptions.find((sellerOption) => sellerOption.key === seller)
    filterChips.push({
      key: `seller-${seller}`,
      label: `Seller: ${option?.label ?? seller}`,
      onRemove: () => updateFilters({ sellers: filters.sellers.filter((value) => value !== seller) }),
    })
  }
  const numericChipFields: Array<{
    field: NumericFilterKey
    label: string
    boundsKey: keyof CandidateFilterBounds
    bound: number
  }> = [
    { field: 'minPrice', label: 'Min price', boundsKey: 'price', bound: filterBounds.price.min },
    { field: 'maxPrice', label: 'Max price', boundsKey: 'price', bound: filterBounds.price.max },
    { field: 'minRating', label: 'Min rating', boundsKey: 'rating', bound: filterBounds.rating.min },
    { field: 'maxRating', label: 'Max rating', boundsKey: 'rating', bound: filterBounds.rating.max },
    { field: 'minReviewCount', label: 'Min reviews', boundsKey: 'reviewCount', bound: filterBounds.reviewCount.min },
    { field: 'maxReviewCount', label: 'Max reviews', boundsKey: 'reviewCount', bound: filterBounds.reviewCount.max },
  ]
  for (const numericField of numericChipFields) {
    const value = filters[numericField.field]
    if (value != null && value !== numericField.bound) {
      filterChips.push({
        key: numericField.field,
        label: `${numericField.label}: ${formatNumericBound(value, numericField.boundsKey)}`,
        onRemove: () => updateFilters({ [numericField.field]: null }),
      })
    }
  }
  const allConditionsSelected = conditionOptions.length === filters.condition.length &&
    conditionOptions.every((condition) => filters.condition.includes(condition))
  if (conditionOptions.length > 0 && !allConditionsSelected) {
    const conditionLabels = filters.condition.map((condition) =>
      condition === 'not_stated' ? 'Not stated' : `${condition[0].toUpperCase()}${condition.slice(1)}`,
    )
    filterChips.push({
      key: 'condition',
      label: `Condition: ${conditionLabels.join(', ') || 'none'}`,
      onRemove: () => updateFilters({ condition: conditionOptions }),
    })
  }
  if (filters.identicalOnly) {
    filterChips.push({
      key: 'identical-only',
      label: 'Likely matches only',
      onRemove: () => updateFilters({ identicalOnly: false }),
    })
  }
  const updateNumericDraft = (field: NumericFilterKey, value: string) => {
    setItemState((current) => {
      const currentState = current.result === result ? current : createItemState(result)
      const previous = currentState.numericInputs[field]
      return {
        ...currentState,
        numericInputs: {
          ...currentState.numericInputs,
          [field]: {
            value,
            error: null,
            hadError: previous.hadError || previous.error != null,
          },
        },
      }
    })
  }
  const validateNumericDraft = (field: NumericFilterKey) => {
    setItemState((current) => {
      const currentState = current.result === result ? current : createItemState(result)
      const draft = currentState.numericInputs[field]
      const fieldConfig = NUMERIC_FIELDS[field]
      const validation = validateNumericFilterInput(
        draft.value,
        field,
        filterBounds[fieldConfig.boundsKey],
        currentState.filters[fieldConfig.otherField],
        draft.hadError,
      )
      return {
        ...currentState,
        filters: { ...currentState.filters, [field]: validation.value },
        page: 1,
        numericInputs: {
          ...currentState.numericInputs,
          [field]: {
            value: validation.displayValue,
            error: validation.error,
            hadError: validation.hadError,
          },
        },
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
    <div className="space-y-6 pb-28 md:pb-0">
      {response && (
        <SearchInsights
          response={response}
          filteredCount={matchingCandidates.length}
          filteredCandidates={matchingCandidates}
          bestValueWeight={bestValueWeight}
          loading={loading}
          isMock={USE_MOCKS}
        />
      )}

      {response && <MobileDock />}
      <ImageInput value={value} onChange={onChange} onSubmit={onSearch} compact />
      {response && (
        <p className="overflow-x-auto whitespace-nowrap text-sm text-slate-600 dark:text-slate-400">
          {response.candidates.length} listings ·{' '}
          {response.candidates.filter((candidate) => candidate.match_label === 'identical').length} likely matches ·{' '}
          {sellerOptions.length} sellers
        </p>
      )}
      {loading && (
        <div role="status" aria-label="Loading listings" className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {Array.from({ length: 3 }, (_, index) => (
            <div key={index} aria-hidden="true" className="flex h-44 animate-pulse gap-3 rounded border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
              <div className="h-24 w-24 flex-none rounded bg-slate-200 dark:bg-slate-800" />
              <div className="flex-1 space-y-3 pt-2">
                <div className="h-4 w-3/4 rounded bg-slate-200 dark:bg-slate-800" />
                <div className="h-4 w-1/2 rounded bg-slate-200 dark:bg-slate-800" />
                <div className="h-3 w-2/3 rounded bg-slate-200 dark:bg-slate-800" />
              </div>
            </div>
          ))}
        </div>
      )}
      {loading && (
        <p role="status" className="text-sm text-sky-700 dark:text-sky-300">
          {response
            ? 'Searching the web… this takes about 10–20 s. Previous results remain visible.'
            : 'Searching the web… this takes about 10–20 s.'}
        </p>
      )}
      {error && <p className="text-sm text-red-600 dark:text-red-400">{error}</p>}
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
          {filteredResponse && (
            <section className="space-y-5">
              <div className="grid items-start gap-6 md:grid-cols-2">
                <div className="min-w-0 space-y-4">
                  <TopThreeList
                    response={filteredResponse}
                    onSelectItem={selectTopPick}
                    pickKeys={['best_value']}
                    title="Best value picks"
                  />

                  {/* Best-value weight slider */}
                  <div className="space-y-2 rounded-lg border
                    border-slate-300 bg-white p-4 shadow-sm
                    dark:border-slate-700 dark:bg-slate-900">

                    <label className="block space-y-2 text-sm">
                      <span className="flex justify-between font-medium">
                        <span>Best-value rating weight</span>
                        <span>{bestValueWeight.toFixed(2)}</span>
                      </span>

                      <input
                        type="range"
                        min="0"
                        max="1"
                        step="0.01"
                        value={bestValueWeight}
                        onChange={(event) =>
                          setBestValueWeight(Number(event.currentTarget.value))
                        }
                        className="w-full accent-sky-600"
                      />
                    </label>

                    <div className="flex justify-between text-xs
                      text-slate-500 dark:text-slate-400">
                      <span>Prioritize price</span>
                      <span>Prioritize rating</span>
                    </div>

                    <p className="text-xs leading-relaxed
                      text-slate-600 dark:text-slate-400">
                      Adjust the slider to balance affordability and
                      adjusted product ratings. The best-value picks
                      and graph update automatically.
                    </p>
                  </div>
                </div>

                <ValueScatter
                  response={filteredResponse}
                  weight={bestValueWeight}
                  onSelectItem={selectTopPick}
                />
              </div>
              <div className="border-t border-slate-200 pt-4 dark:border-slate-800">
                <TopThreeList
                  response={filteredResponse}
                  onSelectItem={selectTopPick}
                  pickKeys={['top_cheapest', 'top_rated']}
                  splitColumns
                />
              </div>
            </section>
          )}
          <section className="space-y-4">
            <div role="tablist" aria-label="Product results" className="flex gap-2 border-b border-slate-200 dark:border-slate-800">
              <button
                type="button"
                role="tab"
                aria-selected={currentTab === 'items'}
                onClick={() => setActiveTab('items')}
                className={`border-b-2 px-3 py-2 text-sm font-medium ${
                  currentTab === 'items'
                    ? 'border-sky-600 text-sky-700 dark:text-sky-400'
                    : 'border-transparent text-slate-600 dark:text-slate-400'
                }`}
              >
                Items
              </button>
              {showSuggestionsTab && <button
                type="button"
                role="tab"
                aria-selected={currentTab === 'suggestions'}
                onClick={() => setActiveTab('suggestions')}
                className={`border-b-2 px-3 py-2 text-sm font-medium ${
                  currentTab === 'suggestions'
                    ? 'border-sky-600 text-sky-700 dark:text-sky-400'
                    : 'border-transparent text-slate-600 dark:text-slate-400'
                }`}
              >
                Suggestions
              </button>}
            </div>
            {currentTab === 'items' ? (
              <div role="tabpanel" className="space-y-4">
                <div className="flex flex-wrap items-end gap-3">
                  <label className="min-w-52 space-y-1 text-sm">
                    <span className="block font-medium">Sort by</span>
                    <select
                      value={filters.sortBy}
                      onChange={(event) => updateFilters({ sortBy: event.currentTarget.value as CandidateFilters['sortBy'] })}
                      className="w-full rounded border border-slate-300 bg-white px-3 py-2 dark:border-slate-700 dark:bg-slate-900"
                    >
                      <option value="price">Price: low to high</option>
                      <option value="adjusted_rating">Adjusted rating: high to low</option>
                      {!isTextMode && <option value="match_score">Match score: high to low</option>}
                      <option value="review_count">Review count: high to low</option>
                    </select>
                  </label>
                  <details className="min-w-48 rounded border border-slate-200 dark:border-slate-800">
                    <summary className="flex cursor-pointer items-center justify-between gap-3 px-4 py-2.5 text-sm font-semibold">
                      <span>Filters</span>
                      <span className="rounded bg-slate-200 px-2 py-0.5 text-xs dark:bg-slate-800">{filterChips.length}</span>
                    </summary>
                    <div className="grid grid-cols-1 gap-4 border-t border-slate-200 p-4 sm:grid-cols-2 lg:grid-cols-3 dark:border-slate-800">
                    <label className="space-y-1 text-sm">
                      <span className="block font-medium">Seller</span>
                      <details className="rounded border border-slate-300 dark:border-slate-700">
                        <summary className="cursor-pointer px-3 py-2">
                          {filters.sellers.length === 0
                            ? 'All sellers'
                            : `${filters.sellers.length} seller${filters.sellers.length === 1 ? '' : 's'} selected`}
                        </summary>
                        <div className="space-y-2 border-t border-slate-200 p-3 dark:border-slate-800">
                          <div className="flex gap-3 text-xs">
                            <button
                              type="button"
                              onClick={() => updateFilters({ sellers: sellerOptions.map((option) => option.key) })}
                              className="font-medium text-sky-700 underline dark:text-sky-400"
                            >
                              Select all
                            </button>
                            <button
                              type="button"
                              onClick={() => updateFilters({ sellers: [] })}
                              className="font-medium text-sky-700 underline dark:text-sky-400"
                            >
                              Clear
                            </button>
                          </div>
                          <div className="max-h-48 space-y-1 overflow-y-auto">
                            {sellerOptions.map((option) => (
                              <label key={option.key} className="flex items-center gap-2 text-sm">
                                <input
                                  type="checkbox"
                                  checked={filters.sellers.includes(option.key)}
                                  onChange={(event) => {
                                    const next = new Set(filters.sellers)
                                    if (event.currentTarget.checked) next.add(option.key)
                                    else next.delete(option.key)
                                    updateFilters({ sellers: [...next] })
                                  }}
                                  className="h-4 w-4"
                                />
                                <span className="min-w-0 flex-1 truncate">{option.label}</span>
                                <span className="text-slate-500 dark:text-slate-400">{option.count}</span>
                              </label>
                            ))}
                          </div>
                        </div>
                      </details>
                    </label>
                    {NUMERIC_RANGES.map((range) => {
                      const numericBounds = filterBounds[range.boundsKey]
                      return (
                        <fieldset key={range.boundsKey} className="space-y-2 text-sm">
                          <legend className="font-medium">{range.label}</legend>
                          <p className="text-xs text-slate-600 dark:text-slate-400">
                            {formatNumericBound(numericBounds.min, range.boundsKey)} to{' '}
                            {formatNumericBound(numericBounds.max, range.boundsKey)}
                          </p>
                          <div className="flex gap-2">
                            {([
                              { field: range.minField, label: 'Min', bound: numericBounds.min },
                              { field: range.maxField, label: 'Max', bound: numericBounds.max },
                            ] as const).map(({ field, label, bound }) => {
                              const draft = numericInputs[field]
                              const errorId = `${field}-error`
                              return (
                                <label key={field} className="min-w-0 flex-1 space-y-1">
                                  <span className="block text-xs">{label}</span>
                                  <input
                                    type="text"
                                    inputMode={range.inputMode}
                                    step={range.step}
                                    aria-label={`${label} ${range.label.toLowerCase()}`}
                                    aria-invalid={Boolean(draft.error)}
                                    aria-describedby={draft.error ? errorId : undefined}
                                    placeholder={formatNumericBound(bound, range.boundsKey)}
                                    value={draft.value}
                                    onChange={(event) => updateNumericDraft(field, event.currentTarget.value)}
                                    onBlur={() => validateNumericDraft(field)}
                                    onKeyDown={(event) => {
                                      if (event.key === 'Enter') {
                                        event.preventDefault()
                                        validateNumericDraft(field)
                                      }
                                    }}
                                    className={`w-full rounded border bg-white px-3 py-2 dark:bg-slate-900 ${draft.error
                                      ? 'border-red-600 dark:border-red-400'
                                      : 'border-slate-300 dark:border-slate-700'}`}
                                  />
                                  {draft.error && (
                                    <span id={errorId} role="alert" className="block text-xs text-red-600 dark:text-red-400">
                                      {draft.error}
                                    </span>
                                  )}
                                </label>
                              )
                            })}
                          </div>
                        </fieldset>
                      )
                    })}
                    {response && hasConditionOptions(response.candidates) && (
                      <fieldset className="space-y-1 text-sm">
                        <legend className="font-medium">Condition</legend>
                        {getConditionOptions(response.candidates).map((condition) => (
                          <label key={condition} className="flex items-center gap-2">
                            <input
                              type="checkbox"
                              checked={filters.condition.includes(condition)}
                              onChange={(event) => {
                                const next = new Set(filters.condition)
                                if (event.currentTarget.checked) next.add(condition)
                                else next.delete(condition)
                                updateFilters({ condition: [...next] })
                              }}
                              className="h-4 w-4"
                            />
                            <span>{condition === 'not_stated'
                              ? 'Not stated'
                              : `${condition[0].toUpperCase()}${condition.slice(1)}`}</span>
                          </label>
                        ))}
                      </fieldset>
                    )}
                    {!isTextMode && (
                      <label className="flex items-center gap-2 self-end pb-2 text-sm">
                        <input
                          type="checkbox"
                          checked={filters.identicalOnly}
                          onChange={(event) => updateFilters({ identicalOnly: event.currentTarget.checked })}
                          className="h-4 w-4"
                        />
                        <span>Likely matches only</span>
                      </label>
                    )}
                    <button
                      type="button"
                      onClick={() => setItemState(createItemState(result))}
                      className="self-end justify-self-start pb-2 text-sm font-medium text-sky-700 underline dark:text-sky-400"
                    >
                      Clear filters
                    </button>
                    </div>
                  </details>
                  <label className="min-w-60 flex-1 space-y-1 text-sm">
                    <span className="block font-medium">Search items</span>
                    <span className="flex w-full rounded border border-slate-300 bg-white dark:border-slate-700 dark:bg-slate-900">
                      <input
                        type="search"
                        value={searchInput}
                        onChange={(event) => updateSearchInput(event.currentTarget.value)}
                        onKeyDown={(event) => {
                          if (event.key === 'Enter') {
                            event.preventDefault()
                            commitSearchInput()
                          }
                        }}
                        className="own-clear-button min-w-0 flex-1 bg-transparent px-3 py-2 outline-none"
                      />
                      {searchInput && (
                        <button
                          type="button"
                          aria-label="Clear search"
                          onClick={clearSearch}
                          className="min-h-11 min-w-11 rounded-r text-slate-600 hover:bg-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-sky-600 dark:text-slate-300 dark:hover:bg-slate-800 dark:focus-visible:ring-sky-400"
                        >
                          ×
                        </button>
                      )}
                    </span>
                  </label>
                  <Pagination
                    totalItems={matchingCandidates.length}
                    currentPage={page}
                    onPageChange={(nextPage) => changePage(nextPage)}
                  />
                </div>
                {filterChips.length > 0 && (
                  <div aria-label="Active filters" className="flex flex-wrap gap-2">
                    {filterChips.map((chip) => (
                      <span key={chip.key} className="inline-flex items-center gap-1 rounded border border-slate-300 bg-slate-100 px-2 py-1 text-xs dark:border-slate-700 dark:bg-slate-900">
                        {chip.label}
                        <button
                          type="button"
                          aria-label={`Remove ${chip.label}`}
                          onClick={chip.onRemove}
                          className="rounded px-1 font-semibold text-slate-600 hover:bg-slate-200 dark:text-slate-300 dark:hover:bg-slate-700"
                        >
                          ×
                        </button>
                      </span>
                    ))}
                  </div>
                )}
                <p className="text-sm text-slate-600 dark:text-slate-400">
                  {searchQuery && `Showing ${matchingCandidates.length} matches for '${searchQuery}'`}
                </p>
                <p className="text-sm text-slate-600 dark:text-slate-400">
                  Showing {matchingCandidates.length === 0 ? 0 : pagination.startIndex + 1} to {pagination.endIndex} of {matchingCandidates.length} items
                </p>
                {visibleCandidates.length === 0 ? (
                  <div className="flex flex-wrap items-center gap-3 text-sm text-slate-500 dark:text-slate-400">
                    {searchQuery ? (
                      <>
                        <p>No items match your search.</p>
                        <button type="button" onClick={clearSearch} className="font-medium text-sky-700 underline dark:text-sky-400">
                          Clear search
                        </button>
                      </>
                    ) : (
                      <>
                        <p>
                          {filters.condition.length === 0
                            ? 'Select at least one condition.'
                            : 'No items match these filters.'}
                        </p>
                        <button type="button" onClick={clearFilters} className="font-medium text-sky-700 underline dark:text-sky-400">
                          Clear filters
                        </button>
                      </>
                    )}
                  </div>
                ) : (
                  <div className="space-y-4">
                    {visibleMainCandidates.length > 0 && (
                      <div className="grid grid-cols-1 items-start gap-3 sm:grid-cols-2 lg:grid-cols-3">
                        {visibleMainCandidates.map((candidate) => (
                          <ProductCard
                            key={candidate.id}
                            id={itemCardId(candidate.id)}
                            candidate={candidate}
                            highlighted={highlightedCandidateId === candidate.id}
                          />
                        ))}
                      </div>
                    )}
                    {visibleOtherCandidates.length > 0 && otherResultCount > 0 && (
                      <details
                        className="space-y-3"
                        open={otherResultsOpen}
                        onToggle={(event) => {
                          const open = event.currentTarget.open
                          setItemState((current) => {
                            const currentState = current.result === result ? current : createItemState(result)
                            return currentState.otherResultsOpen === open ? current : { ...currentState, otherResultsOpen: open }
                          })
                        }}
                      >
                        <summary
                          title="Not matched to your photo. May include listings we couldn't check."
                          className="cursor-pointer text-lg font-semibold"
                        >
                          Other results ({otherResultCount})
                        </summary>
                        <div className="grid grid-cols-1 items-start gap-3 sm:grid-cols-2 lg:grid-cols-3">
                          {visibleOtherCandidates.map((candidate) => (
                            <ProductCard
                              key={candidate.id}
                              id={itemCardId(candidate.id)}
                              candidate={candidate}
                              highlighted={highlightedCandidateId === candidate.id}
                            />
                          ))}
                        </div>
                      </details>
                    )}
                  </div>
                )}
                <Pagination
                  totalItems={matchingCandidates.length}
                  currentPage={page}
                  onPageChange={(nextPage) => changePage(nextPage)}
                  onBottomPageChange={(nextPage) => changePage(nextPage, true)}
                />
              </div>
            ) : (
              <div role="tabpanel" className="space-y-4">
                {suggestions.length === 0 ? (
                  <p className="text-sm text-slate-500 dark:text-slate-400">No suggestions available yet.</p>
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
                  <p className="text-sm text-slate-500 dark:text-slate-400">Choose a suggestion to see matching products.</p>
                ) : !selectedSuggestionData ? (
                  <p className="text-sm text-slate-500 dark:text-slate-400">Choose a suggestion to see matching products.</p>
                ) : suggestedCandidates.length ? (
                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
                    {suggestedCandidates.map((candidate) => (
                      <ProductCard key={candidate.id} candidate={candidate} />
                    ))}
                  </div>
                ) : (
                  <p className="text-sm text-slate-500 dark:text-slate-400">No products for this suggestion.</p>
                )}
              </div>
            )}
          </section>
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
