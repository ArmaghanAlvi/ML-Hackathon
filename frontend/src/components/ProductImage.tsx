import { useRef, useState } from 'react'

interface Props {
  src: string
  title: string
}

export default function ProductImage({ src, title }: Props) {
  const dialogRef = useRef<HTMLDialogElement>(null)
  const [failed, setFailed] = useState(false)

  if (failed) {
    return (
      <div className="flex h-24 w-24 flex-none items-center
        justify-center rounded bg-slate-100 p-2 text-center
        text-xs text-slate-500 dark:bg-slate-800
        dark:text-slate-400">
        Image unavailable
      </div>
    )
  }

  return (
    <>
      <button
        type="button"
        onClick={() => dialogRef.current?.showModal()}
        aria-label={`Enlarge image of ${title}`}
        title="Click to enlarge"
        className="group relative h-24 w-24 flex-none
          cursor-zoom-in overflow-hidden rounded bg-white
          focus-visible:ring-2 focus-visible:ring-sky-500"
      >
        <img
          src={src}
          alt={title}
          loading="lazy"
          onError={() => setFailed(true)}
          className="h-full w-full object-contain
            transition-transform duration-200
            group-hover:scale-105 motion-reduce:transition-none"
        />

        <span className="absolute bottom-1 right-1 rounded
          bg-black/60 p-1 text-white">
          <svg
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
            className="h-4 w-4"
            aria-hidden="true"
          >
            <circle cx="10" cy="10" r="6" />
            <path d="m15 15 5 5M7 10h6M10 7v6" />
          </svg>
        </span>
      </button>

      <dialog
        ref={dialogRef}
        aria-label={`Enlarged image of ${title}`}
        onClick={(event) => {
          if (event.target === event.currentTarget) {
            dialogRef.current?.close()
          }
        }}
        className="fixed inset-0 m-auto w-[92vw] max-w-3xl
          max-h-[90dvh] overflow-auto rounded-2xl
          bg-white p-4 text-slate-900 shadow-2xl
          backdrop:bg-black/70 dark:bg-slate-900
          dark:text-slate-100"
      >
        <div className="flex items-center justify-between
          gap-4 pb-3">
          <h2 className="text-sm font-semibold sm:text-base">
            {title}
          </h2>

          <button
            type="button"
            onClick={() => dialogRef.current?.close()}
            aria-label="Close enlarged image"
            className="flex h-9 w-9 flex-none items-center
              justify-center rounded-full text-2xl
              hover:bg-slate-100 dark:hover:bg-slate-800"
          >
            &times;
          </button>
        </div>

        <div className="rounded-lg bg-white p-2">
          <img
            src={src}
            alt={title}
            loading="lazy"
            className="mx-auto max-h-[70dvh] w-full
              object-contain"
          />
        </div>

        <p className="mt-3 text-center text-xs
          text-slate-500 dark:text-slate-400">
          Click outside or press Esc to close
        </p>
      </dialog>
    </>
  )
}