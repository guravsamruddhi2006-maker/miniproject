/**
 * Builds the human-review payloads sent to `POST /api/audit/{id}/review`.
 *
 * Only metrics that the reviewer actually edited send a `corrected_value`.
 * Unchanged metrics are approved without a correction so the backend records
 * them as verified rather than manually edited.
 */

export function buildApprovePayload(metrics = [], comments = '') {
  const metricUpdates = metrics.map((metric) => {
    if (metric.status === 'MANUALLY_EDITED') {
      return {
        metric_name: metric.name,
        decision: 'EDIT',
        corrected_value: metric.value,
        reviewer_notes: metric.validation_notes || 'Verified by human reviewer',
      }
    }

    return {
      metric_name: metric.name,
      decision: 'APPROVE',
      reviewer_notes: metric.validation_notes || 'Verified by human reviewer',
    }
  })

  return {
    overall_decision: 'APPROVE',
    metric_updates: metricUpdates,
    comments: comments || 'All metrics confirmed and reconciled against filing.',
  }
}

export function buildRejectPayload(comments = '') {
  return {
    overall_decision: 'REJECT',
    metric_updates: [],
    comments: comments || 'Filing rejected due to discrepancies.',
  }
}
