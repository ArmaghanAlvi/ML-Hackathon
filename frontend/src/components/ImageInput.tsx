// Owner: Stream D · Roadmap: Stage 5b
// Purpose: photo upload (camera, library, files, screenshots), image URL, optional text refinement.
// Big photos are shrunk before upload (lib/prepareImage); small JPEG/PNG files are sent unchanged so
// cached demo photos still hit the backend cache.
import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type Dispatch,
  type FormEvent,
  type SetStateAction,
} from 'react'
import { prepareImage } from '../lib/prepareImage'
import type { SearchRequest } from '../types/api'

export interface ImageInputValue {
  request: SearchRequest
  previewSrc: string | null
}

interface Props {
  value: ImageInputValue
  onChange: Dispatch<SetStateAction<ImageInputValue>>
  onSubmit: (value: ImageInputValue) => void
  disabled?: boolean
  compact?: boolean
}

export default function ImageInput({ value, onChange, onSubmit, disabled, compact = false }: Props) {
  const [error, setError] = useState<string | null>(null)
  const [selectedFileName, setSelectedFileName] = useState<string | null>(null)
  const fileInputRef = useRef<HTMLInputElement>(null)

  const setImageFile = useCallback(async (file: File, submitSearch = false) => {
    try {
      const { dataUrl } = await prepareImage(file)
      const base64 = dataUrl.slice(dataUrl.indexOf(',') + 1)
      const nextValue: ImageInputValue = {
        request: {
          ...value.request,
          image_base64: base64,
          image_url: null,
          box: null,
          text: value.request.text?.trim() || null,
        },
        previewSrc: dataUrl,
      }
      onChange(nextValue)
      if (submitSearch) onSubmit(nextValue)
      setError(null)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not read the selected image.')
    }
  }, [onChange, onSubmit, value.request])

  useEffect(() => {
    function handlePaste(event: ClipboardEvent) {
      const items = event.clipboardData?.items
      if (!items) return

      for (const item of Array.from(items)) {
        if (!item.type.startsWith('image/')) continue

        const pastedFile = item.getAsFile()
        if (!pastedFile) continue

        event.preventDefault()
        void setImageFile(pastedFile)
        break
      }
    }

    document.addEventListener('paste', handlePaste)
    return () => document.removeEventListener('paste', handlePaste)
  }, [setImageFile])

  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    setError(null)
    const imageUrl = value.request.image_url?.trim()
    const text = value.request.text?.trim()
    if (!value.request.image_base64 && !imageUrl) {
      if (compact && text) {
        onSubmit({ request: { text }, previewSrc: null })
      } else {
        setError(compact
          ? 'Add a photo, an image URL, or search text.'
          : 'Add a photo or an image URL, or use the search-by-name box below.')
      }
      return
    }

    onSubmit({
      request: {
        ...value.request,
        image_url: value.request.image_base64 ? null : imageUrl,
        text: text || null,
      },
      previewSrc: value.previewSrc,
    })
  }

  const textOnlyCompact = compact &&
    !value.request.image_base64 &&
    !value.request.image_url?.trim() &&
    Boolean(value.request.text?.trim())
  const field = 'w-full rounded border border-slate-300 bg-white px-3 py-2 dark:border-slate-700 dark:bg-slate-900'

  return (
    <form onSubmit={handleSubmit} className={compact ? 'flex flex-wrap items-center gap-3 rounded-lg border border-slate-200 bg-white p-3 dark:border-slate-800 dark:bg-slate-900' : 'space-y-3'}>
      {textOnlyCompact ? (
        <div className="flex min-w-0 flex-1 items-center gap-3">
          <p className="min-w-0 flex-1 truncate text-sm" title={value.request.text?.trim()}>
            {value.request.text?.trim()}
          </p>
          <button
            type="button"
            disabled={disabled}
            onClick={() => fileInputRef.current?.click()}
            className="flex-none rounded border border-slate-300 px-3 py-2 text-sm font-medium dark:border-slate-700"
          >
            Add a photo
          </button>
          <input
            ref={fileInputRef}
            type="file"
            accept="image/*"
            onChange={(event) => {
              const file = event.currentTarget.files?.[0]
              event.currentTarget.value = ''
              if (file) void setImageFile(file, true)
            }}
            className="sr-only"
          />
        </div>
      ) : (
        <>
          {compact && (
            value.previewSrc ? (
              <img src={value.previewSrc} alt="Current search image" className="h-12 w-12 flex-none rounded object-cover" />
            ) : (
              <div className="flex h-12 w-12 flex-none items-center justify-center rounded bg-slate-100 text-xs text-slate-500 dark:bg-slate-800">
                No image
              </div>
            )
          )}
          <label className={compact
            ? 'cursor-pointer rounded border border-slate-300 px-3 py-2 text-sm font-medium dark:border-slate-700'
            : 'flex min-h-28 cursor-pointer flex-col items-center justify-center gap-1 rounded border-2 border-dashed border-slate-400 bg-slate-50 px-5 py-4 text-center text-slate-900 hover:border-sky-600 hover:bg-sky-50 focus-within:outline-none focus-within:ring-2 focus-within:ring-sky-600 focus-within:ring-offset-2 dark:border-slate-500 dark:bg-slate-900 dark:text-slate-100 dark:hover:border-sky-400 dark:hover:bg-slate-800 dark:focus-within:ring-sky-400 dark:focus-within:ring-offset-slate-950'}>
            {compact && <span>Replace image</span>}
            <input
              type="file"
              accept="image/*"
              onChange={(event) => {
                const file = event.currentTarget.files?.[0]
                event.currentTarget.value = ''
                if (file) {
                  setSelectedFileName(file.name)
                  void setImageFile(file)
                }
              }}
              className="sr-only"
            />
            {!compact && (
            <>
              {value.previewSrc ? (
                <>
                  <img
                    src={value.previewSrc}
                    alt="Selected search image"
                    className="mb-2 max-h-56 max-w-full rounded-lg object-contain"
                  />

                  <span className="max-w-full break-all text-sm font-medium">
                    {value.request.image_base64
                      ? selectedFileName ?? 'Selected image'
                      : 'Selected image URL'}
                  </span>

                  <span className="text-xs text-slate-600 dark:text-slate-300">
                    Click to replace image
                  </span>
                </>
              ) : (
                <span className="font-medium">
                  Choose a photo or take one
                </span>
              )}
            </>
          )}
          </label>
          <label className={compact ? 'min-w-40 flex-1' : 'block space-y-1'}>
            <span className={compact ? 'sr-only' : 'text-sm font-medium'}>…or image URL</span>
            <input
              type="url"
              placeholder={compact ? 'Image URL' : 'https://example.com/product.jpg'}
              value={value.request.image_url ?? ''}
              onChange={(e) => {
                const imageUrl = e.currentTarget.value
                onChange((current) => ({
              request: {
                ...current.request,
                image_base64: null,
                image_url: imageUrl || null,
                box: null,
              },
              previewSrc: imageUrl || null,
                }))
                setError(null)
              }}
              className={field}
            />
          </label>
          <label className={compact ? 'min-w-40 flex-1' : 'block space-y-1'}>
            <span className={compact ? 'sr-only' : 'text-sm font-medium'}>Refine (optional)</span>
            <input
              type="text"
              placeholder='e.g. "yellow version"'
              value={value.request.text ?? ''}
              onChange={(e) => {
                const text = e.currentTarget.value
                onChange((current) => ({
                  ...current,
                  request: { ...current.request, text },
                }))
              }}
              className={field}
            />
          </label>
        </>
      )}
      {error && <p className="text-sm text-red-600">{error}</p>}
      {!textOnlyCompact && (
        <button
          type="submit"
          disabled={disabled}
          className="rounded bg-sky-600 px-4 py-2 font-medium text-white disabled:opacity-50"
        >
          Search
        </button>
      )}
    </form>
  )
}
