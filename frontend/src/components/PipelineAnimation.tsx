// Owner: Stream D · Roadmap: Stage 5f
interface Props {
  timings: Record<string, number>
  cached: boolean
}

export default function PipelineAnimation({ timings, cached }: Props) {
  return (
    <section className="flex items-center gap-3 text-sm">
      <details className="min-w-0">
        <summary className="cursor-pointer font-medium text-slate-700 dark:text-slate-200">
          Search details
        </summary>
        <ol className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-slate-600 dark:text-slate-400">
          {Object.entries(timings).map(([step, ms]) => (
            <li key={step}>{step}: {Math.round(ms)} ms</li>
          ))}
        </ol>
      </details>
      {cached && (
        <span className="rounded bg-slate-200 px-2 py-0.5 text-xs font-medium text-slate-700 dark:bg-slate-800 dark:text-slate-200">
          Saved results
        </span>
      )}
    </section>
  )
}
