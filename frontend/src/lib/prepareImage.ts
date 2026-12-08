// Owner: Stream D · Roadmap: Stage 9b (speed on phones)
// Purpose: shrink big photos in the browser before upload, and leave small ones byte-for-byte unchanged.
//
// Why only big ones: the backend's SerpApi cache key comes from the exact photo (contract C4), and the
// demo photos are cached ahead of time. Re-encoding a small JPEG/PNG would change its bytes, so every
// cached demo search would miss. A 12 MP phone photo (3–8 MB, +1/3 as base64) is slow on cellular data
// and can hit the backend's 8 MB limit (bad_image); those get shrunk, which also turns iPhone HEIC into
// JPEG and applies the EXIF rotation.

export const SHRINK_ABOVE_BYTES = 1_500_000
export const MAX_SIDE_PX = 1600
export const JPEG_QUALITY = 0.85
const PASS_THROUGH_TYPES = new Set(['image/jpeg', 'image/png'])

/** True if the file should be re-encoded: bigger than SHRINK_ABOVE_BYTES, or not a JPEG/PNG (e.g. HEIC). */
export function needsShrink(file: { size: number; type: string }): boolean {
  return file.size > SHRINK_ABOVE_BYTES || !PASS_THROUGH_TYPES.has(file.type.toLowerCase())
}

/** Width/height that fit inside maxSide on the long side, keeping the aspect ratio. Never upscales. */
export function fitWithin(width: number, height: number, maxSide = MAX_SIDE_PX): { width: number; height: number } {
  const longSide = Math.max(width, height)
  if (longSide <= maxSide || longSide <= 0) return { width, height }
  const scale = maxSide / longSide
  return { width: Math.max(1, Math.round(width * scale)), height: Math.max(1, Math.round(height * scale)) }
}

export function readAsDataUrl(file: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result))
    reader.onerror = () => reject(reader.error)
    reader.readAsDataURL(file)
  })
}

async function shrinkToJpeg(file: File): Promise<string> {
  const bitmap = await createImageBitmap(file, { imageOrientation: 'from-image' })
  try {
    const { width, height } = fitWithin(bitmap.width, bitmap.height)
    const canvas = document.createElement('canvas')
    canvas.width = width
    canvas.height = height
    const ctx = canvas.getContext('2d')
    if (!ctx) throw new Error('Canvas is not available')
    ctx.drawImage(bitmap, 0, 0, width, height)
    return canvas.toDataURL('image/jpeg', JPEG_QUALITY)
  } finally {
    bitmap.close()
  }
}

/**
 * Data URL to upload for `file`. Small JPEG/PNG files are returned unchanged (so cached demo photos still
 * hit the cache); anything else is shrunk to JPEG. If shrinking fails (e.g. a browser that can't decode
 * HEIC), the original file is used and the backend decides.
 */
export async function prepareImage(file: File): Promise<{ dataUrl: string; shrunk: boolean }> {
  if (!needsShrink(file)) return { dataUrl: await readAsDataUrl(file), shrunk: false }
  try {
    return { dataUrl: await shrinkToJpeg(file), shrunk: true }
  } catch {
    return { dataUrl: await readAsDataUrl(file), shrunk: false }
  }
}
