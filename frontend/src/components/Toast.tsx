import {
  createContext,
  useContext,
  useState,
  useEffect,
  useRef,
} from 'react'
import type { ReactNode } from 'react'

type ToastType = 'success' | 'error' | 'info'

interface ToastItem {
  id: number
  message: string
  type: ToastType
}

type ShowToast = (
  message: string,
  type?: ToastType
) => void

const ToastContext = createContext<ShowToast | null>(null)

export function useToast() {
  const context = useContext(ToastContext)

  if (!context) {
    throw new Error('useToast must be used inside ToastProvider')
  }

  return context
}

const styles: Record<ToastType, string> = {
  success: 'border-l-emerald-500 text-emerald-600 dark:text-emerald-400',
  error: 'border-l-red-500 text-red-600 dark:text-red-400',
  info: 'border-l-sky-500 text-sky-600 dark:text-sky-400',
}

const symbols: Record<ToastType, string> = {
  success: '✓',
  error: '!',
  info: 'i',
}

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<ToastItem[]>([])
  const nextId = useRef(0)

  const timers = useRef(
    new Map<number, ReturnType<typeof setTimeout>>()
  )

  function dismissToast(id: number) {
    const timer = timers.current.get(id)

    if (timer !== undefined) {
      clearTimeout(timer)
    }

    timers.current.delete(id)
    setToasts((current) => current.filter((t) => t.id !== id))
  }

  function showToast(message: string, type: ToastType = 'info') {
    const id = ++nextId.current

    setToasts((current) => [...current, { id, message, type }])

    timers.current.set(
      id,
      setTimeout(() => dismissToast(id), 1000)
    )
  }

  useEffect(() => {
    const activeTimers = timers.current

    return () => {
      activeTimers.forEach((timer) => clearTimeout(timer))
      activeTimers.clear()
    }
  }, [])

  return (
    <ToastContext.Provider value={showToast}>
      {children}

      <div className="pointer-events-none fixed inset-x-4
        top-4 z-[100] flex flex-col gap-2
        sm:left-auto sm:w-96">

        {toasts.map((toast) => (
          <div
            key={toast.id}
            className={`pointer-events-auto flex items-start
              gap-3 rounded-lg border border-l-4
              border-slate-200 bg-white p-4 shadow-lg
              dark:border-slate-700 dark:bg-slate-900
              animate-toast-in ${styles[toast.type]}`}
          >
            <span
              aria-hidden="true"
              className="flex h-6 w-6 flex-none items-center
                justify-center rounded-full border-2
                border-current text-sm font-bold"
            >
              {symbols[toast.type]}
            </span>

            <p
              role={toast.type === 'error' ? 'alert' : 'status'}
              className="min-w-0 flex-1 break-words text-sm
                font-medium text-slate-800 dark:text-slate-100"
            >
              {toast.message}
            </p>

            <button
              type="button"
              onClick={() => dismissToast(toast.id)}
              aria-label="Dismiss notification"
              className="flex h-6 w-6 flex-none items-center
                justify-center rounded text-xl
                text-slate-400 hover:bg-slate-100
                hover:text-slate-700 dark:hover:bg-slate-800
                dark:hover:text-white"
            >
              &times;
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  )
}