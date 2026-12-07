import { useState, type FormEvent } from 'react'
import type { ImageInputValue } from './ImageInput'

interface Props {
  onSubmit: (value: ImageInputValue) => void
  disabled?: boolean
}

export default function TextSearchBox({ onSubmit, disabled = false }: Props) {
  const [text, setText] = useState('')
  const query = text.trim()

  function handleSubmit(event: FormEvent) {
    event.preventDefault()
    if (!query || disabled) return

    onSubmit({ request: { text: query }, previewSrc: null })
  }

  return (
    <section className="space-y-4">
      <div className="flex items-center gap-3" aria-hidden="true">
        <span className="h-px flex-1 bg-slate-300 dark:bg-slate-700" />
        <span className="text-sm font-medium text-slate-500 dark:text-slate-400">or</span>
        <span className="h-px flex-1 bg-slate-300 dark:bg-slate-700" />
      </div>
      <div className="space-y-3 rounded border border-slate-300 bg-white p-4 dark:border-slate-700 dark:bg-slate-900">
        <h2 className="text-lg font-semibold">No photo? Search by name</h2>
        <form onSubmit={handleSubmit} className="space-y-3">
          <label htmlFor="product-name-query" className="block space-y-1">
            <span className="text-sm font-medium">Product name or description</span>
            <input
              id="product-name-query"
              type="text"
              value={text}
              onChange={(event) => setText(event.currentTarget.value)}
              className="w-full rounded border border-slate-300 bg-white px-3 py-2 text-slate-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-600 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100 dark:focus-visible:ring-sky-400"
            />
          </label>
          <div className="flex flex-wrap items-center gap-3">
            <button
              type="submit"
              disabled={!query || disabled}
              className="rounded border border-slate-300 bg-slate-100 px-4 py-2 text-sm font-medium text-slate-800 hover:bg-slate-200 disabled:cursor-not-allowed disabled:opacity-50 dark:border-slate-600 dark:bg-slate-800 dark:text-slate-100 dark:hover:bg-slate-700"
            >
              Search
            </button>
            <p className="text-xs text-slate-600 dark:text-slate-400">
              Results aren't visually verified.
            </p>
          </div>
        </form>
      </div>
    </section>
  )
}