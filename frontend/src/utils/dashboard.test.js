import { describe, it, expect } from 'vitest'
import { summarizeAudits } from './dashboard'

describe('summarizeAudits', () => {
  it('returns zeroed statistics and a null accuracy for an empty history', () => {
    expect(summarizeAudits([])).toEqual({
      totalAudits: 0,
      pendingCount: 0,
      approvedCount: 0,
      avgXbrl: null,
    })
  })

  it('derives counts and average XBRL accuracy from backend records', () => {
    const history = [
      { status: 'PENDING_REVIEW', xbrl_accuracy: 90 },
      { status: 'APPROVED', xbrl_accuracy: 100 },
      { status: 'COMPLETED', xbrl_accuracy: 95 },
      { status: 'REJECTED' },
    ]

    expect(summarizeAudits(history)).toEqual({
      totalAudits: 4,
      pendingCount: 1,
      approvedCount: 2,
      avgXbrl: 95,
    })
  })

  it('ignores non-numeric accuracy values', () => {
    const history = [
      { status: 'APPROVED', xbrl_accuracy: '95' },
      { status: 'APPROVED', xbrl_accuracy: null },
    ]

    expect(summarizeAudits(history).avgXbrl).toBeNull()
  })
})
