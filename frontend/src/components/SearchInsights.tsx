import { useEffect, useState } from 'react'
import type { SearchResponse, Candidate } from '../types/api'
import DecisionAdvisor from './DecisionAdvisor'

interface Props {
  response: SearchResponse
  filteredCount: number
  filteredCandidates: Candidate[]
  bestValueWeight: number
  loading?: boolean
  isMock?: boolean
}

type Panel = 'summary' | 'ml' | null

function Stat({ label, value }: {
  label: string
  value: string | number
}) {
  return (
    <div className="rounded-xl border border-slate-200
      bg-white p-3 dark:border-slate-700 dark:bg-slate-900">
      <p className="text-xs text-slate-500 dark:text-slate-400">
        {label}
      </p>
      <p className="mt-1 break-words text-xl font-bold">
        {value}
      </p>
    </div>
  )
}

function Explanation({ title, children }: {
  title: string
  children: string
}) {
  return (
    <div className="rounded-lg border border-slate-200
      bg-white p-3 dark:border-slate-700 dark:bg-slate-900">
      <h3 className="text-sm font-semibold text-sky-700
        dark:text-sky-400">
        {title}
      </h3>
      <p className="mt-1 text-xs leading-relaxed
        text-slate-600 dark:text-slate-400">
        {children}
      </p>
    </div>
  )
}

export default function SearchInsights({
  response,
  filteredCount,
  filteredCandidates,
  bestValueWeight,
  loading = false,
  isMock = false,
}: Props) {
  const [panel, setPanel] = useState<Panel>(null)
  useEffect(() => {
  function handleOpenPanel(event: Event) {
    const requested = (event as CustomEvent<string>).detail

    if (requested === 'summary' || requested === 'ml') {
      setPanel(requested)
    } else {
      setPanel(null)
    }
  }

  window.addEventListener(
    'snapshop:open-panel',
    handleOpenPanel
  )

  return () => {
    window.removeEventListener(
      'snapshop:open-panel',
      handleOpenPanel
    )
  }
}, [])

  useEffect(() => {
    if (!panel) return

    function handleKeyDown(event: KeyboardEvent) {
      if (
        event.key === 'Escape' &&
        !document.querySelector('dialog[open]')
      ) {
        setPanel(null)
      }
    }

    window.addEventListener('keydown', handleKeyDown)

    return () => {
      window.removeEventListener('keydown', handleKeyDown)
    }
  }, [panel])

  const candidates = response.candidates
  const total = candidates.length
  const isText = response.mode === 'text'

  const identical = candidates.filter(
    c => c.match_label === 'identical'
  ).length

  const similar = candidates.filter(
    c => c.match_label === 'similar'
  ).length

  const none = candidates.filter(
    c => c.match_label === 'none'
  ).length

  const sellers = new Set(
    candidates.map(c => c.source.trim()).filter(Boolean)
  ).size

  const eligible = candidates.filter(
    c => isText || c.match_label === 'identical'
      || c.match_label === 'similar'
  )

  const priced = eligible.filter(
    c => typeof c.price === 'number'
      && Number.isFinite(c.price)
      && c.price > 0
  )

  const currencies = new Set(priced.map(c => c.currency))

  const lowestPrice = priced.length > 0 && currencies.size === 1
    ? `${priced[0].currency} ${Math.min(
        ...priced.map(c => c.price!)
      ).toFixed(2)}`
    : currencies.size > 1
      ? 'Mixed currencies'
      : 'N/A'

  const highestPrice = priced.length > 0 && currencies.size === 1
    ? `${priced[0].currency} ${Math.max(
        ...priced.map(c => c.price!)
      ).toFixed(2)}`
    : 'N/A'

  const ratings = eligible
    .map(c => c.rating)
    .filter((r): r is number =>
      typeof r === 'number' && Number.isFinite(r)
    )

  const averageRating = ratings.length
    ? (ratings.reduce((sum, r) => sum + r, 0)
        / ratings.length).toFixed(2)
    : 'N/A'

  const scores = candidates
    .map(c => c.match_score)
    .filter((s): s is number =>
      typeof s === 'number' && Number.isFinite(s)
    )

  const averageScore = scores.length
    ? `${(scores.reduce((sum, s) => sum + s, 0)
        / scores.length * 100).toFixed(1)}%`
    : 'N/A'

  const reviewsScanned = candidates.reduce(
    (sum, c) => sum + (c.reviews_scanned ?? 0), 0
  )

  const trustCount = candidates.filter(
    c => c.trust_rating != null
  ).length

  const adjustedCount = candidates.filter(
    c => c.adjusted_rating != null
  ).length

  const distribution = [
    { label: 'Identical', count: identical, color: 'bg-emerald-500' },
    { label: 'Similar', count: similar, color: 'bg-amber-500' },
    { label: 'None', count: none, color: 'bg-slate-400' },
  ]

  const tabStyle = `flex items-center gap-2 rounded-r-lg
    bg-sky-600 px-1.5 py-3 text-xs font-semibold
    text-white shadow-md hover:bg-sky-700
    focus-visible:ring-2 focus-visible:ring-sky-400
    [writing-mode:vertical-rl] rotate-180`

  return (
    <>
      {/* Small vertical tabs */}
      <div className={`fixed right-0 bottom-[75dvh] z-[55]
        hidden md:flex translate-y-full -mt-20 flex-col gap-2
        transition-transform duration-300
        motion-reduce:transition-none
        ${panel ? 'translate-x-full' : 'translate-x-0'}`}
      >
        <button
          type="button"
          className={tabStyle}
          onClick={() => setPanel('summary')}
          aria-label="Open search summary"
          aria-expanded={panel === 'summary'}
          aria-controls="search-insights-drawer"
          tabIndex={panel ? -1 : 0}
        >
          <span aria-hidden="true">▥</span>
          Summary
        </button>

        <button
          type="button"
          className={tabStyle}
          onClick={() => setPanel('ml')}
          aria-label="Open ML insights"
          aria-expanded={panel === 'ml'}
          aria-controls="search-insights-drawer"
          tabIndex={panel ? -1 : 0}
        >
          <span aria-hidden="true">✧</span>
          ML Insights
        </button>
      </div>

      {panel && (
        <div
            className="fixed inset-0 z-[64] bg-transparent"
            onClick={() => setPanel(null)}
            aria-hidden="true"
        />
        )}
      {/* Shared slide-out drawer */}
      <aside
        id="search-insights-drawer"
        aria-label="Search insights"
        aria-hidden={!panel}
        inert={!panel}
        className={`fixed inset-y-0 left-0 md:left-auto md:right-0 z-[65]
          flex w-[min(88vw,360px)] flex-col
          border-r md:border-r-0 md:border-l border-slate-200
          bg-slate-50 text-slate-900 shadow-2xl
          transition-transform duration-300 ease-in-out
          motion-reduce:transition-none
          dark:border-slate-700 dark:bg-slate-950
          dark:text-slate-100
          ${panel ? 'translate-x-0' : '-translate-x-full md:translate-x-full'}`}
      >
        {/* Header */}
        <div className="border-b border-slate-200
          bg-white p-4 dark:border-slate-800
          dark:bg-slate-900">

          <div className="flex items-center justify-between">
            <h2 className="text-lg font-bold">
              {panel === 'ml' ? 'ML Insights' : 'Search Summary'}
            </h2>

            <button
              type="button"
              onClick={() => setPanel(null)}
              title="Collapse panel"
              aria-label="Collapse insights panel"
              className="flex h-8 w-8 items-center
                justify-center rounded-lg border
                border-slate-300 hover:bg-slate-100
                dark:border-slate-700
                dark:hover:bg-slate-800"
            >
              <svg
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
                strokeLinecap="round"
                strokeLinejoin="round"
                className="h-5 w-5"
                aria-hidden="true"
              >
                <path
                d="m9 6 6 6-6 6"
                className="rotate-180 origin-center md:rotate-0"
                />
              </svg>
            </button>
          </div>

          <p className="mt-1 text-xs text-slate-500
            dark:text-slate-400">
            Insights from your current search
          </p>

          {/* Switch panels without collapsing */}
          <div className="mt-3 flex gap-1 rounded-lg
            bg-slate-100 p-1 dark:bg-slate-800">
            {(['summary', 'ml'] as const).map(type => (
              <button
                key={type}
                type="button"
                aria-pressed={panel === type}
                onClick={() => setPanel(type)}
                className={`flex-1 rounded-md py-2
                  text-xs font-medium transition-colors
                  ${panel === type
                    ? 'bg-white text-sky-700 shadow-sm dark:bg-slate-700 dark:text-sky-300'
                    : 'text-slate-500 dark:text-slate-400'}`}
              >
                {type === 'summary' ? 'Summary' : 'ML Insights'}
              </button>
            ))}
          </div>
        </div>

        {/* Scrollable content */}
        <div className="min-h-0 flex-1 space-y-4
          overflow-y-auto overscroll-contain p-4">

          {isMock && (
            <p className="rounded-lg bg-amber-100 p-3
              text-xs text-amber-800 dark:bg-amber-950
              dark:text-amber-300">
              Showing illustrative mock data.
            </p>
          )}

          {loading && (
            <p role="status" className="rounded-lg
              bg-sky-100 p-3 text-xs text-sky-800
              dark:bg-sky-950 dark:text-sky-300">
              Searching... Showing previous results until
              the new search completes.
            </p>
          )}

          {panel === 'summary' ? (
            <>
             <DecisionAdvisor
                candidates={filteredCandidates}
                isText={isText}
                weight={bestValueWeight}
                />
              {/* Overview statistics */}
              <div className="grid grid-cols-2 gap-2">
                <Stat label="Total listings" value={total} />
                <Stat label="Matching filters" value={filteredCount} />
                <Stat label="Sellers" value={sellers} />
                <Stat
                  label="Average rating"
                  value={averageRating === 'N/A'
                    ? 'N/A' : `${averageRating} / 5`}
                />
                <Stat label="Lowest price" value={lowestPrice} />
                <Stat label="Highest price" value={highestPrice} />
                <Stat label="Reviews analyzed" value={reviewsScanned} />
                <Stat label="Trust-rated items" value={trustCount} />
              </div>

              <p className="text-xs text-slate-500
                dark:text-slate-400">
                Price and rating statistics exclude non-matches.
                All statistics describe the search before filters,
                except Matching filters.
              </p>

              {/* Match distribution */}
              {!isText && (
                <section className="space-y-3 rounded-xl
                  border border-slate-200 bg-white p-3
                  dark:border-slate-700 dark:bg-slate-900">

                  <h3 className="text-sm font-semibold">
                    Match distribution
                  </h3>

                  <div className="flex h-3 overflow-hidden
                    rounded-full bg-slate-200 dark:bg-slate-700">
                    {distribution.map(item => (
                      <div
                        key={item.label}
                        className={`${item.color}
                          transition-all duration-300`}
                        style={{
                          width: `${total
                            ? item.count / total * 100
                            : 0}%`
                        }}
                      />
                    ))}
                  </div>

                  {distribution.map(item => (
                    <div key={item.label}
                      className="flex items-center gap-2 text-sm">
                      <span className={`h-2.5 w-2.5
                        rounded-full ${item.color}`} />
                      <span>{item.label}</span>
                      <span className="ml-auto font-medium">
                        {item.count}
                        <span className="ml-1 text-xs font-normal
                          text-slate-500 dark:text-slate-400">
                          ({total
                            ? (item.count / total * 100).toFixed(0)
                            : 0}%)
                        </span>
                      </span>
                    </div>
                  ))}
                </section>
              )}

              {/* Backend-reported timings */}
              {Object.keys(response.timings_ms ?? {}).length > 0 && (
                <section className="space-y-3 rounded-xl
                  border border-slate-200 bg-white p-3
                  dark:border-slate-700 dark:bg-slate-900">
                  <h3 className="text-sm font-semibold">
                    Processing timings
                  </h3>

                  {Object.entries(response.timings_ms).map(
                    ([stage, milliseconds]) => (
                      <div key={stage}
                        className="flex justify-between gap-2 text-xs">
                        <span className="capitalize text-slate-600
                          dark:text-slate-400">
                          {stage.replace(/_/g, ' ')}
                        </span>
                        <span className="font-medium">
                          {(milliseconds / 1000).toFixed(2)}s
                        </span>
                      </div>
                    )
                  )}

                  <p className="text-xs text-slate-500">
                    {response.cached
                      ? 'This response used cached data.'
                      : 'Timings reported by the backend.'}
                  </p>
                </section>
              )}

              {isText && (
                <Explanation title="Text search">
                  Visual matching statistics are unavailable because
                  this search did not include an image.
                </Explanation>
              )}
            </>
          ) : (
            <>
              {/* Actual ML outputs */}
              <h3 className="text-sm font-semibold">
                Search analysis
              </h3>

              <div className="grid grid-cols-2 gap-2">
                {!isText && (
                  <>
                    <Stat label="Average match score" value={averageScore} />
                    <Stat label="Returned image boxes"
                      value={response.detections.length} />
                  </>
                )}
                <Stat label="Reviews analyzed" value={reviewsScanned} />
                <Stat label="Adjusted ratings" value={adjustedCount} />
                <Stat label="Trust-rated items" value={trustCount} />
                <Stat label="Pareto-optimal items"
                  value={response.frontier.length} />
              </div>

              <h3 className="text-sm font-semibold">
                How SnapShop works
              </h3>

              {!isText && (
                <>
                  <Explanation title="01 · Object detection">
                    SnapShop isolates a region of the input image
                    before comparing products. If detection is
                    unavailable, the whole image can be used.
                    A manually selected region can also override
                    automatic detection.
                  </Explanation>

                  <Explanation title="02 · Visual product matching">
                    Candidate product images are compared with the
                    selected input image to calculate a similarity
                    score. Higher scores indicate stronger visual
                    similarity, not a guaranteed probability of
                    an exact match.
                  </Explanation>

                  <Explanation title="03 · Match classification">
                    Similarity scores help classify products into
                    Identical, Similar and None categories.
                    Different models and settings may produce
                    different classifications. Verify the exact
                    product details before buying.
                  </Explanation>
                </>
              )}

              <Explanation title="04 · Bayesian adjusted rating">
                Products with fewer reviews receive ratings closer
                to the average of the eligible product pool.
                Products with many reviews retain more of their
                original retailer rating. This reduces the influence
                of unusually high ratings with very few reviews.
              </Explanation>

              <Explanation title="05 · ML review trust rating">
                The review model estimates how helpful review text
                is. More helpful reviews receive greater weight
                when calculating the trust rating, alongside the
                adjusted rating. Helpfulness does not prove that
                a review is genuine.
              </Explanation>

              <Explanation title="06 · Pareto frontier">
                A product is Pareto-optimal when no other eligible
                product is both at least as affordable and at least
                as highly adjusted-rated, with an improvement
                in at least one of these attributes.
              </Explanation>

              <Explanation title="07 · Best value ranking">
                SnapShop combines normalized adjusted ratings
                and logarithmic prices to calculate value.
                The value slider lets you prioritize affordability
                or product ratings.
              </Explanation>

              <div className="rounded-lg bg-slate-200/60 p-3
                text-xs leading-relaxed text-slate-600
                dark:bg-slate-800 dark:text-slate-400">
                <strong>Limitations</strong>
                <p className="mt-1">
                  Visual similarity is not proof of product identity.
                  Review coverage may be incomplete, prices may
                  change, and some products may lack ratings.
                  These statistics describe this search, not the
                  model's overall evaluation accuracy.
                </p>
              </div>
            </>
          )}
        </div>

        {/* Footer */}
        <div className="border-t border-slate-200
          bg-white p-3 text-center text-xs
          text-slate-500 dark:border-slate-800
          dark:bg-slate-900 dark:text-slate-400">
          SnapShop · Intelligent product discovery
        </div>
      </aside>
    </>
  )
}