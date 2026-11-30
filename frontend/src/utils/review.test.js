import { describe, it, expect } from 'vitest'
import { buildApprovePayload, buildRejectPayload } from './review'

describe('buildApprovePayload', () => {
  it('only sends corrected values for manually edited metrics', () => {
    const metrics = [
      { name: 'Total Revenue', value: 100, status: 'AUTO_VERIFIED' },
      {
        name: 'Net Income',
        value: 50,
        status: 'MANUALLY_EDITED',
        validation_notes: 'Adjusted against footnote',
      },
    ]

    const payload = buildApprovePayload(metrics, 'Reviewed')

    expect(payload.overall_decision).toBe('APPROVE')
    expect(payload.comments).toBe('Reviewed')
    expect(payload.metric_updates).toEqual([
      {
        metric_name: 'Total Revenue',
        decision: 'APPROVE',
        reviewer_notes: 'Verified by human reviewer',
      },
      {
        metric_name: 'Net Income',
        decision: 'EDIT',
        corrected_value: 50,
        reviewer_notes: 'Adjusted against footnote',
      },
    ])
    expect(payload.metric_updates[0].corrected_value).toBeUndefined()
  })

  it('uses a default sign-off comment', () => {
    const payload = buildApprovePayload([], '')

    expect(payload.comments).toBe(
      'All metrics confirmed and reconciled against filing.',
    )
    expect(payload.metric_updates).toEqual([])
  })
})

describe('buildRejectPayload', () => {
  it('rejects without metric corrections', () => {
    expect(buildRejectPayload('')).toEqual({
      overall_decision: 'REJECT',
      metric_updates: [],
      comments: 'Filing rejected due to discrepancies.',
    })
  })

  it('keeps reviewer comments', () => {
    expect(buildRejectPayload('Numbers do not reconcile').comments).toBe(
      'Numbers do not reconcile',
    )
  })
})
