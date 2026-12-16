import { describe, it, expect } from 'vitest'
import {
  buildApprovePayload,
  buildRejectPayload,
  buildSaveCorrectionsBatchPayload,
  buildSaveCorrectionsPayload,
  isCorrectedMetric,
} from './review'

describe('buildSaveCorrectionsPayload', () => {
  it('stages a correction with a mandatory reason and keeps the filing pending', () => {
    const payload = buildSaveCorrectionsPayload(
      { name: 'Net Income', value: 50 },
      'Adjusted against footnote 12',
      'Correction staged',
    )

    expect(payload).toEqual({
      overall_decision: 'SAVE',
      metric_updates: [
        {
          metric_name: 'Net Income',
          decision: 'EDIT',
          corrected_value: 50,
          reviewer_notes: 'Adjusted against footnote 12',
        },
      ],
      comments: 'Correction staged',
    })
  })

  it('requires a reason', () => {
    expect(() =>
      buildSaveCorrectionsPayload({ name: 'Net Income', value: 50 }, '   '),
    ).toThrow(/reason is required/i)
  })
})

describe('buildSaveCorrectionsBatchPayload', () => {
  it('re-saves only metrics that differ from their original extraction', () => {
    const payload = buildSaveCorrectionsBatchPayload(
      [
        { name: 'Total Revenue', value: 100, status: 'AUTO_VERIFIED' },
        {
          name: 'Net Income',
          value: 50,
          original_value: 40,
          status: 'MANUALLY_EDITED',
          validation_notes: 'Tied to footnote 12.',
        },
      ],
      'Checkpoint',
    )

    expect(payload).toEqual({
      overall_decision: 'SAVE',
      metric_updates: [
        {
          metric_name: 'Net Income',
          decision: 'EDIT',
          corrected_value: 50,
          reviewer_notes: 'Tied to footnote 12.',
        },
      ],
      comments: 'Checkpoint',
    })
  })
})

describe('buildApprovePayload', () => {
  it('does not resend corrected values that were already persisted', () => {
    const metrics = [
      { name: 'Total Revenue', value: 100, status: 'AUTO_VERIFIED' },
      {
        name: 'Net Income',
        value: 50,
        original_value: 40,
        status: 'MANUALLY_EDITED',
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
        decision: 'APPROVE',
        reviewer_notes: 'Auditor correction reviewed and approved',
      },
    ])
    expect(payload.metric_updates[1].corrected_value).toBeUndefined()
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
  it('requires a written rejection reason', () => {
    expect(() => buildRejectPayload('')).toThrow(/reason is required/i)
    expect(() => buildRejectPayload('   ')).toThrow(/reason is required/i)
  })

  it('keeps the reviewer reason and sends no metric corrections', () => {
    expect(buildRejectPayload('Numbers do not reconcile')).toEqual({
      overall_decision: 'REJECT',
      metric_updates: [],
      comments: 'Numbers do not reconcile',
    })
  })
})

describe('isCorrectedMetric', () => {
  it('detects a value that differs from the original extraction', () => {
    expect(
      isCorrectedMetric({ value: 50, original_value: 40 }),
    ).toBe(true)
    expect(
      isCorrectedMetric({ value: 50, original_value: 50 }),
    ).toBe(false)
    expect(isCorrectedMetric({ value: 50, original_value: null })).toBe(false)
  })
})
