/**
 * Derives dashboard statistics from backend audit history.
 * No fallback accuracy values are invented on the client.
 */

const PENDING_STATUSES = new Set(['PENDING_REVIEW', 'FLAGGED'])
const APPROVED_STATUSES = new Set(['APPROVED', 'COMPLETED'])

export function summarizeAudits(history = []) {
  const totalAudits = history.length
  // "Awaiting action" is every filing that still needs a human decision. The
  // legacy FLAGGED status is included so old rows are never hidden from the
  // reviewer queue.
  const pendingCount = history.filter((item) =>
    PENDING_STATUSES.has(item.status),
  ).length
  const approvedCount = history.filter((item) =>
    APPROVED_STATUSES.has(item.status),
  ).length
  const rejectedCount = history.filter(
    (item) => item.status === 'REJECTED',
  ).length

  const accuracyValues = history
    .map((item) => item.xbrl_accuracy)
    .filter((value) => typeof value === 'number' && Number.isFinite(value))

  const avgXbrl =
    accuracyValues.length > 0
      ? accuracyValues.reduce((sum, value) => sum + value, 0) /
        accuracyValues.length
      : null

  return { totalAudits, pendingCount, approvedCount, rejectedCount, avgXbrl }
}
