export function togglePinnedCandidateId(
  pinnedIds: string[],
  candidateId: string,
  limit = 6,
): string[] {
  if (pinnedIds.includes(candidateId)) {
    return pinnedIds.filter((id) => id !== candidateId)
  }
  return [...pinnedIds, candidateId].slice(-limit)
}