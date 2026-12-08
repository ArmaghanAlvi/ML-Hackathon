import { createContext, useContext, useState } from 'react'
import type { ReactNode } from 'react'
import type { Candidate } from '../types/api'
import { useToast } from './Toast'

interface CompareContextValue {
  items: Candidate[]
  isAdded: (candidate: Candidate) => boolean
  addItem: (candidate: Candidate) => void
  removeItem: (candidate: Candidate) => void
  clearAll: () => void
}

// Use the product's listing information instead of relying
// on IDs that may be reused across different searches.
export function getCompareKey(candidate: Candidate): string {
  return JSON.stringify([
    candidate.link,
    candidate.title,
    candidate.source,
    candidate.condition ?? '',
    candidate.currency,
    candidate.price ?? null,
  ])
}

const CompareContext = createContext<CompareContextValue | null>(null)

export function useCompare() {
  const context = useContext(CompareContext)

  if (!context) {
    throw new Error('useCompare must be used inside CompareProvider')
  }

  return context
}

export function CompareProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<Candidate[]>([])
  const showToast = useToast()

  function isAdded(candidate: Candidate) {
    const key = getCompareKey(candidate)

    return items.some((item) => getCompareKey(item) === key)
  }

  function addItem(candidate: Candidate) {
    if (isAdded(candidate)) return

    setItems((current) =>
      current.some((item) =>
        getCompareKey(item) === getCompareKey(candidate)
      )
        ? current
        : [...current, candidate]
    )

    showToast('Product added to comparison.', 'success')
  }

  function removeItem(candidate: Candidate) {
    setItems((current) =>
      current.filter((item) =>
        getCompareKey(item) !== getCompareKey(candidate)
      )
    )

    showToast('Product removed from comparison.', 'info')
  }

  function clearAll() {
    setItems([])
    showToast('Comparison list cleared.', 'info')
  }

  return (
    <CompareContext.Provider
      value={{ items, isAdded, addItem, removeItem, clearAll }}
    >
      {children}
    </CompareContext.Provider>
  )
}