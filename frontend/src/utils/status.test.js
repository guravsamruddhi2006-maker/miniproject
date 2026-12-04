import { describe, it, expect } from 'vitest'
import { statusLabel } from './status'

describe('statusLabel', () => {
  it('maps every canonical backend status to one consistent label', () => {
    expect(statusLabel('APPROVED')).toBe('Approved')
    expect(statusLabel('COMPLETED')).toBe('Completed')
    expect(statusLabel('PENDING_REVIEW')).toBe('Pending Review')
    expect(statusLabel('FLAGGED')).toBe('Flagged')
    expect(statusLabel('REJECTED')).toBe('Rejected')
  })

  it('accepts lowercase or padded values from the API', () => {
    expect(statusLabel(' approved ')).toBe('Approved')
    expect(statusLabel('pending_review')).toBe('Pending Review')
  })

  it('humanizes unknown statuses without hiding the backend value', () => {
    expect(statusLabel('ON_HOLD')).toBe('On Hold')
    expect(statusLabel('ESCALATED')).toBe('Escalated')
  })

  it('handles a missing status', () => {
    expect(statusLabel(null)).toBe('Unknown')
    expect(statusLabel('')).toBe('Unknown')
  })
})
