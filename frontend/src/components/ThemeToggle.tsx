import type { Theme } from '../lib/theme'

interface Props {
  theme: Theme
  onToggle: () => void
}

export default function ThemeToggle({ theme, onToggle }: Props) {
  const isDark = theme === 'dark'

  return (
    <button
      type="button"
      role="switch"
      aria-label="Dark mode"
      aria-checked={isDark}
      title={`Dark mode ${isDark ? 'on' : 'off'}`}
      onClick={onToggle}
      className="inline-flex min-h-11 min-w-16 items-center justify-center rounded-full p-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-600 focus-visible:ring-offset-2 dark:focus-visible:ring-sky-400 dark:focus-visible:ring-offset-slate-950"
    >
      <span className="relative flex h-7 w-14 items-center justify-between rounded-full bg-slate-300 px-1 dark:bg-slate-700">
        <span aria-hidden="true" className={`relative z-10 ${isDark ? 'text-slate-500' : 'text-amber-600'}`}>
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" className="h-4 w-4">
            <circle cx="12" cy="12" r="3.5" />
            <path strokeLinecap="round" d="M12 2v2m0 16v2M4.93 4.93l1.42 1.42m11.3 11.3 1.42 1.42M2 12h2m16 0h2M4.93 19.07l1.42-1.42m11.3-11.3 1.42-1.42" />
          </svg>
        </span>
        <span aria-hidden="true" className={`relative z-10 ${isDark ? 'text-indigo-700' : 'text-slate-500'}`}>
          <svg viewBox="0 0 24 24" fill="currentColor" className="h-4 w-4">
            <path d="M20.2 15.1A8.5 8.5 0 0 1 8.9 3.8 8.6 8.6 0 1 0 20.2 15.1Z" />
          </svg>
        </span>
        <span
          aria-hidden="true"
          className={`absolute left-0.5 top-0.5 h-6 w-6 rounded-full bg-white shadow transition-transform ${isDark ? 'translate-x-7' : ''}`}
        />
      </span>
    </button>
  )
}