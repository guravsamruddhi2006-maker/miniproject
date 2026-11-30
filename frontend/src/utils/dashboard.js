/**
 * Derives dashboard statistics from backend audit history.
 * No fallback accuracy values are invented on the client.
 */

export function summarizeAudits(history = []) {
  const totalAudits = history.length
  const pendingCount = history.filter(
    (item) => item.status === 'PENDING_REVIEW',
  ).length
  const approvedCount = history.filter(
    (item) => item.status === 'APPROVED' || item.status === 'COMPLETED',
  ).length

  const accuracyValues = history
    .map((item) => item.xbrl_accuracy)
    .filter((value) => typeof value === 'number' && Number.isFinite(value))

  const avgXbrl =
    accuracyValues.length > 0
      ? accuracyValues.reduce((sum, value) => sum + value, 0) /
        accuracyValues.length
      : null

  return { totalAudits, pendingCount, approvedCount, avgXbrl }
}
