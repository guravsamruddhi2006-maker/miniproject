/**
 * Timezone-aware timestamp parsing and display helpers.
 *
 * The backend stores UTC in SQLite. Legacy rows (and SQLite defaults such as
 * `CURRENT_TIMESTAMP`) are serialized as naive strings like
 * `2026-12-29 04:44:39`; newer values may include `Z` or an explicit offset.
 * A naive timestamp must be interpreted as UTC, never as browser local time.
 * Display conversion intentionally omits a fixed timezone so `toLocaleString`
 * uses the browser's current local timezone.
 */

const ISO_TIMESTAMP_RE =
  /^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?)(Z|[+-]\d{2}:?\d{2})?$/i

export function parseUtcTimestamp(value) {
  if (value instanceof Date) {
    return Number.isNaN(value.getTime()) ? null : value
  }
  if (typeof value === 'number') {
    const fromNumber = new Date(value)
    return Number.isNaN(fromNumber.getTime()) ? null : fromNumber
  }
  if (typeof value !== 'string') return null

  const trimmed = value.trim()
  if (!trimmed) return null

  if (/^\d{4}-\d{2}-\d{2}$/.test(trimmed)) {
    const dateOnly = new Date(`${trimmed}T00:00:00Z`)
    return Number.isNaN(dateOnly.getTime()) ? null : dateOnly
  }

  const match = trimmed.match(ISO_TIMESTAMP_RE)
  if (!match) {
    const fallback = new Date(trimmed)
    return Number.isNaN(fallback.getTime()) ? null : fallback
  }

  const [, datePart, rawTime, rawZone] = match
  const timePart = rawTime.length === 5 ? `${rawTime}:00` : rawTime
  let zone = rawZone ? rawZone.toUpperCase() : 'Z'
  if (zone !== 'Z' && !zone.includes(':')) {
    zone = `${zone.slice(0, 3)}:${zone.slice(3)}`
  }

  const parsed = new Date(`${datePart}T${timePart}${zone}`)
  return Number.isNaN(parsed.getTime()) ? null : parsed
}

/**
 * Formats a stored UTC timestamp in the browser's local timezone.
 * Tests may pass `{ timeZone, locale }` for deterministic assertions; the app
 * itself calls this without overrides so each user sees their own local time.
 */
export function formatLocalTimestamp(value, options = {}) {
  const parsed = parseUtcTimestamp(value)
  if (!parsed) return ''
  const { locale, timeZone } = options
  return parsed.toLocaleString(locale, {
    ...(timeZone ? { timeZone } : {}),
  })
}
