/**
 * Single source of truth for audit status labels.
 *
 * The backend stores canonical enum values (APPROVED, COMPLETED,
 * PENDING_REVIEW, FLAGGED, REJECTED). Those values are never rewritten in the
 * database; only their presentation is normalised here so the Dashboard, the
 * Review page and the History page always show identical wording.
 */

export const STATUS_LABELS = Object.freeze({
  APPROVED: 'Approved',
  COMPLETED: 'Completed',
  PENDING_REVIEW: 'Pending Review',
  FLAGGED: 'Flagged',
  REJECTED: 'Rejected',
})

function humanizeStatus(status) {
  return String(status)
    .trim()
    .replace(/[_-]+/g, ' ')
    .toLowerCase()
    .replace(/\b\w/g, (character) => character.toUpperCase())
}

/**
 * Returns the display label for a backend audit status.
 * Unknown values fall back to a readable form of the raw value.
 */
export function statusLabel(status) {
  if (!status) return 'Unknown'
  const key = String(status).trim().toUpperCase()
  return STATUS_LABELS[key] || humanizeStatus(status)
}
