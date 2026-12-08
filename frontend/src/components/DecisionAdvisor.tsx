import type { Candidate } from '../types/api'
import { weightedValue } from '../lib/ranking'
import { useCompare } from './CompareContext'

interface Props {
  candidates: Candidate[]
  isText: boolean
  weight: number
}

interface Recommendation {
  label: string
  icon: string
  color: string
  candidate: Candidate
  reason: string
}

function validNumber(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value)
}

function formatPrice(candidate: Candidate): string {
  if (!validNumber(candidate.price) || candidate.price <= 0) {
    return 'Price unavailable'
  }

  try {
    return new Intl.NumberFormat('en-US', {
      style: 'currency',
      currency: candidate.currency || 'USD',
    }).format(candidate.price)
  } catch {
    return `${candidate.currency} ${candidate.price.toFixed(2)}`
  }
}

function highest(
  candidates: Candidate[],
  score: (candidate: Candidate) => number | null | undefined
): Candidate | undefined {
  return candidates
    .filter(candidate => validNumber(score(candidate)))
    .sort((a, b) => score(b)! - score(a)!)[0]
}

export default function DecisionAdvisor({
  candidates,
  isText,
  weight,
}: Props) {
  const { isAdded, addItem } = useCompare()

  // Exclude products classified as non-matches.
  const eligible = candidates.filter(candidate =>
    isText ||
    candidate.match_label === 'identical' ||
    candidate.match_label === 'similar'
  )

  const identical = eligible.filter(
    candidate => candidate.match_label === 'identical'
  )

  const priced = eligible.filter(candidate =>
    validNumber(candidate.price) && candidate.price > 0
  )

  const identicalPriced = identical.filter(candidate =>
    validNumber(candidate.price) && candidate.price > 0
  )

  // Prefer identical products for budget recommendations.
  const budgetPool = identicalPriced.length
    ? identicalPriced
    : priced

  // Avoid comparing prices across different currencies.
  const sameCurrency =
    new Set(priced.map(candidate => candidate.currency)).size <= 1

  const cheapest = sameCurrency
    ? [...budgetPool].sort(
        (a, b) => a.price! - b.price!
      )[0]
    : undefined

  const bestTrust = highest(
    eligible.filter(candidate =>
      (candidate.reviews_scanned ?? 0) > 0
    ),
    candidate => candidate.trust_rating
  )

  const bestRating = highest(
    eligible,
    candidate => candidate.adjusted_rating
  )

  const closestMatch = isText
    ? undefined
    : highest(eligible, candidate => candidate.match_score)

  // Reuse SnapShop's existing value-ranking algorithm.
  const rankInputs = priced.map(candidate => ({
    id: candidate.id,
    price: candidate.price!,
    rating: candidate.rating ?? null,
    review_count: candidate.review_count ?? null,
  }))

  const adjusted: Record<string, number> = {}

  for (const candidate of priced) {
    if (validNumber(candidate.adjusted_rating)) {
      adjusted[candidate.id] = candidate.adjusted_rating
    }
  }

  const valueScores = sameCurrency
    ? weightedValue(rankInputs, adjusted, weight)
    : {}

  const bestValue = highest(
    priced,
    candidate => valueScores[candidate.id]
  )

  const recommendations: Recommendation[] = []

  if (cheapest) {
    recommendations.push({
      label: 'Best budget choice',
      icon: '💰',
      color: 'text-emerald-600 dark:text-emerald-400',
      candidate: cheapest,
      reason: identicalPriced.length
        ? `Lowest listed price among ${identicalPriced.length} priced identical matches.`
        : 'Lowest listed price among qualifying results.',
    })
  }

  if (bestValue) {
    recommendations.push({
      label: 'Best overall value',
      icon: '⚖',
      color: 'text-sky-600 dark:text-sky-400',
      candidate: bestValue,
      reason: `Highest value score using your current preferences: ${Math.round((1 - weight) * 100)}% price and ${Math.round(weight * 100)}% rating.`,
    })
  }

  if (bestTrust) {
    recommendations.push({
      label: 'Highest trust rating',
      icon: '🛡',
      color: 'text-violet-600 dark:text-violet-400',
      candidate: bestTrust,
      reason: `Helpfulness-weighted rating of ${bestTrust.trust_rating!.toFixed(2)}/5, based on ${bestTrust.reviews_scanned} analyzed reviews.`,
    })
  }

  if (closestMatch) {
    recommendations.push({
      label: 'Closest visual match',
      icon: '◎',
      color: 'text-indigo-600 dark:text-indigo-400',
      candidate: closestMatch,
      reason: `Highest visual similarity score: ${(closestMatch.match_score! * 100).toFixed(1)}%. This is a similarity measure, not a probability of identity.`,
    })
  }

  if (bestRating) {
    recommendations.push({
      label: 'Highest adjusted rating',
      icon: '★',
      color: 'text-amber-600 dark:text-amber-400',
      candidate: bestRating,
      reason: `Bayesian adjusted rating of ${bestRating.adjusted_rating!.toFixed(2)}/5, accounting for the number of retailer reviews.`,
    })
  }

  return (
    <section className="space-y-3">

      {/* Section heading */}
      <div>
        <div className="flex items-center gap-2">
          <svg
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="1.8"
            strokeLinecap="round"
            strokeLinejoin="round"
            className="h-5 w-5 text-sky-600
              dark:text-sky-400"
            aria-hidden="true"
          >
            <path d="M12 3l2.5 6.5L21 12
              l-6.5 2.5L12 21l-2.5-6.5
              L3 12l6.5-2.5L12 3Z" />
          </svg>

          <h3 className="text-base font-bold">
            Smart Recommendations
          </h3>
        </div>

        <p className="mt-1 text-xs leading-relaxed
          text-slate-500 dark:text-slate-400">
          Recommendations based on {eligible.length} qualifying
          products, your active filters and value preferences.
        </p>
      </div>

      {/* Mixed-currency warning */}
      {!sameCurrency && (
        <p className="rounded-lg bg-amber-100 p-3
          text-xs text-amber-800 dark:bg-amber-950
          dark:text-amber-300">
          Price-based recommendations are unavailable
          because these listings use different currencies.
        </p>
      )}

      {/* Empty state */}
      {recommendations.length === 0 && (
        <div className="rounded-xl border border-dashed
          border-slate-300 p-5 text-center
          dark:border-slate-700">
          <p className="text-sm font-medium">
            No recommendations available
          </p>
          <p className="mt-1 text-xs text-slate-500">
            Try adjusting your filters or searching again.
          </p>
        </div>
      )}

      {/* Recommendation cards */}
      {recommendations.map(recommendation => {
        const candidate = recommendation.candidate
        const added = isAdded(candidate)

        return (
          <article
            key={recommendation.label}
            className="space-y-3 rounded-xl border
              border-slate-200 bg-white p-3
              dark:border-slate-700 dark:bg-slate-900"
          >
            {/* Award label */}
            <div className={`flex items-center gap-2
              text-sm font-semibold ${recommendation.color}`}>
              <span aria-hidden="true">
                {recommendation.icon}
              </span>
              {recommendation.label}
            </div>

            {/* Product information */}
            <div className="flex items-start gap-3">
              {candidate.image_url && (
                <img
                  src={candidate.image_url}
                  alt={candidate.title}
                  loading="lazy"
                  className="h-16 w-16 flex-none
                    rounded-lg bg-white object-contain"
                  onError={event => {
                    event.currentTarget.style.visibility = 'hidden'
                  }}
                />
              )}

              <div className="min-w-0 flex-1">
                <p className="line-clamp-2 text-sm font-semibold">
                  {candidate.title}
                </p>

                <p className="mt-1 text-lg font-bold">
                  {formatPrice(candidate)}
                </p>

                <p className="text-xs text-slate-500
                  dark:text-slate-400">
                  {candidate.source}
                </p>

                {validNumber(candidate.rating) && (
                  <p className="mt-1 text-xs">
                    <span className="text-amber-500">★ </span>
                    {candidate.rating.toFixed(1)}
                    {candidate.review_count != null && (
                      <span className="text-slate-500">
                        {' '}({candidate.review_count.toLocaleString()} reviews)
                      </span>
                    )}
                  </p>
                )}

                {candidate.condition && (
                  <p className="mt-1 text-xs capitalize
                    text-slate-500">
                    {candidate.condition}
                  </p>
                )}
              </div>
            </div>

            {/* Explanation */}
            <div className="rounded-lg bg-slate-100 p-2.5
              dark:bg-slate-800">
              <p className="text-xs font-semibold">
                Why this product?
              </p>
              <p className="mt-1 text-xs leading-relaxed
                text-slate-600 dark:text-slate-400">
                {recommendation.reason}
              </p>
            </div>

            {/* Product actions */}
            <div className="flex gap-2">
              {/^https?:\/\//i.test(candidate.link) && (
                <a
                  href={candidate.link}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="flex-1 rounded-lg border
                    border-slate-300 px-2 py-2
                    text-center text-xs font-medium
                    hover:bg-slate-100
                    dark:border-slate-700
                    dark:hover:bg-slate-800"
                >
                  Visit store ↗
                </a>
              )}

              <button
                type="button"
                disabled={added}
                onClick={() => addItem(candidate)}
                className={`flex-1 rounded-lg border
                  px-2 py-2 text-xs font-medium
                  transition-colors
                  ${added
                    ? 'border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-800 dark:bg-emerald-950 dark:text-emerald-400'
                    : 'border-sky-200 text-sky-700 hover:bg-sky-50 dark:border-sky-800 dark:text-sky-400 dark:hover:bg-sky-950'
                  }`}
              >
                {added ? '✓ Added' : '+ Compare'}
              </button>
            </div>
          </article>
        )
      })}

      {/* Disclaimer */}
      <p className="text-xs leading-relaxed text-slate-500
        dark:text-slate-400">
        Recommendations reflect available search data, not
        independent product testing. Verify specifications,
        condition, shipping costs and retailer information
        before purchasing.
      </p>
    </section>
  )
}