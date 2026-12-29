import { describe, it, expect } from 'vitest'
import { parseUtcTimestamp, formatLocalTimestamp } from './time'

const IST = { locale: 'en-US', timeZone: 'Asia/Kolkata' }

describe('parseUtcTimestamp', () => {
  it('treats SQLite/SQLite-style naive timestamps as UTC', () => {
    const legacy = parseUtcTimestamp('2026-12-29 04:44:39')
    expect(legacy.toISOString()).toBe('2026-12-29T04:44:39.000Z')
  })

  it('preserves the instant for Z, numeric offsets, and fractional seconds', () => {
    const utc = parseUtcTimestamp('2026-12-29T04:44:39.564284Z')
    const offsetZero = parseUtcTimestamp('2026-12-29T04:44:39+00:00')
    const ist = parseUtcTimestamp('2026-12-29T10:14:39+05:30')
    const east = parseUtcTimestamp('2026-12-29T10:14:39+0530')

    expect(offsetZero.toISOString()).toBe('2026-12-29T04:44:39.000Z')
    expect(ist.toISOString()).toBe('2026-12-29T04:44:39.000Z')
    expect(east.toISOString()).toBe('2026-12-29T04:44:39.000Z')
    expect(utc.toISOString()).toBe('2026-12-29T04:44:39.564Z')
  })

  it('returns null for missing or invalid values', () => {
    expect(parseUtcTimestamp(null)).toBeNull()
    expect(parseUtcTimestamp('')).toBeNull()
    expect(parseUtcTimestamp('not-a-timestamp')).toBeNull()
  })
})

describe('formatLocalTimestamp', () => {
  it('converts a naive UTC database timestamp to India local time', () => {
    expect(formatLocalTimestamp('2026-12-29 04:44:39', IST)).toBe(
      '12/29/2026, 10:14:39 AM',
    )
  })

  it('does not double-convert timestamps that already carry timezone info', () => {
    expect(formatLocalTimestamp('2026-12-29T04:44:39Z', IST)).toBe(
      '12/29/2026, 10:14:39 AM',
    )
    expect(formatLocalTimestamp('2026-12-29T04:44:39+00:00', IST)).toBe(
      '12/29/2026, 10:14:39 AM',
    )
    expect(formatLocalTimestamp('2026-12-29T10:14:39+05:30', IST)).toBe(
      '12/29/2026, 10:14:39 AM',
    )
  })

  it('handles date boundaries across month, year, and leap day', () => {
    expect(formatLocalTimestamp('2026-12-31T18:29:59Z', IST)).toBe(
      '12/31/2026, 11:59:59 PM',
    )
    expect(formatLocalTimestamp('2026-12-31T20:00:00Z', IST)).toBe(
      '1/1/2027, 1:30:00 AM',
    )
    expect(formatLocalTimestamp('2028-02-28T20:30:00Z', IST)).toBe(
      '2/29/2028, 2:00:00 AM',
    )
  })

  it('uses the requested local timezone without a hardcoded offset', () => {
    expect(
      formatLocalTimestamp('2026-12-29T04:44:39Z', {
        locale: 'en-US',
        timeZone: 'UTC',
      }),
    ).toBe('12/29/2026, 4:44:39 AM')
    expect(
      formatLocalTimestamp('2026-12-29T04:44:39Z', {
        locale: 'en-US',
        timeZone: 'America/New_York',
      }),
    ).toBe('12/28/2026, 11:44:39 PM')
  })

  it('returns an empty string for invalid timestamps', () => {
    expect(formatLocalTimestamp(null)).toBe('')
    expect(formatLocalTimestamp('')).toBe('')
    expect(formatLocalTimestamp('not-a-timestamp')).toBe('')
  })
})
