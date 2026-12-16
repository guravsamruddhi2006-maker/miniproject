/**
 * Builds the human-review payloads sent to `POST /api/audit/{id}/review`.
 *
 * Corrections are persisted immediately with `SAVE`, which keeps the filing in
 * `PENDING_REVIEW`. `APPROVE` only records the final decision; it never resends
 * corrected values, because those are already in the append-only trail.
 */

export function isCorrectedMetric(metric) {
  return (
    metric?.original_value !== null &&
    metric?.original_value !== undefined &&
    Number(metric.original_value) !== Number(metric.value)
  )
}

export function buildSaveCorrectionsPayload(metric, reason, comments = '') {
  const reviewerNotes = String(reason || '').trim()
  if (!reviewerNotes) {
    throw new Error('A reason is required when correcting a metric.')
  }
  return {
    overall_decision: 'SAVE',
    metric_updates: [
      {
        metric_name: metric.name,
        decision: 'EDIT',
        corrected_value: metric.value,
        reviewer_notes: reviewerNotes,
      },
    ],
    comments: comments || 'Auditor correction saved for review.',
  }
}

/**
 * Persists every already-corrected metric again from the decision panel.
 *
 * The per-metric dialog saves each correction immediately; this explicit
 * checkpoint keeps the same values and reasons in the append-only trail without
 * approving the filing. It never sends a value that is still equal to the
 * original extraction.
 */
export function buildSaveCorrectionsBatchPayload(metrics = [], comments = '') {
  const metricUpdates = metrics
    .filter((metric) => isCorrectedMetric(metric))
    .map((metric) => ({
      metric_name: metric.name,
      decision: 'EDIT',
      corrected_value: metric.value,
      reviewer_notes:
        metric.validation_notes || 'Correction retained from earlier review.',
    }))

  return {
    overall_decision: 'SAVE',
    metric_updates: metricUpdates,
    comments: comments || 'Auditor corrections saved; filing remains pending review.',
  }
}

export function buildApprovePayload(metrics = [], comments = '') {
  const metricUpdates = metrics.map((metric) => ({
    metric_name: metric.name,
    decision: 'APPROVE',
    reviewer_notes: isCorrectedMetric(metric)
      ? 'Auditor correction reviewed and approved'
      : metric.validation_notes || 'Verified by human reviewer',
  }))

  return {
    overall_decision: 'APPROVE',
    metric_updates: metricUpdates,
    comments: comments || 'All metrics confirmed and reconciled against filing.',
  }
}

export function buildRejectPayload(reason) {
  const trimmed = String(reason || '').trim()
  if (!trimmed) {
    throw new Error('A rejection reason is required.')
  }
  return {
    overall_decision: 'REJECT',
    metric_updates: [],
    comments: trimmed,
  }
}
