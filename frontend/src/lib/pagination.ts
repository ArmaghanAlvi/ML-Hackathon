/** Items per page in the item list. */
export const PAGE_SIZE = 25

export interface PaginationState {
  page: number
  pageCount: number
  pageNumbers: number[]
  startIndex: number
  endIndex: number
}

export function getPaginationState(
  totalItems: number,
  requestedPage: number,
  pageSize = PAGE_SIZE,
  windowSize = 5,
): PaginationState {
  const total = Math.max(0, Math.floor(totalItems))
  const size = Math.max(1, Math.floor(pageSize))
  const visibleWindow = Math.max(1, Math.floor(windowSize))
  const pageCount = Math.ceil(total / size)
  const page = pageCount === 0
    ? 1
    : Math.min(pageCount, Math.max(1, Math.floor(requestedPage)))
  const numberCount = Math.min(visibleWindow, pageCount)
  const firstPage = pageCount === 0
    ? 0
    : Math.max(1, Math.min(page - Math.floor(visibleWindow / 2), pageCount - numberCount + 1))
  const pageNumbers = Array.from({ length: numberCount }, (_, index) => firstPage + index)
  const startIndex = total === 0 ? 0 : (page - 1) * size

  return {
    page,
    pageCount,
    pageNumbers,
    startIndex,
    endIndex: Math.min(total, startIndex + size),
  }
}