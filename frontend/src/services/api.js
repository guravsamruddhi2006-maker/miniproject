/**
 * Centralized API client for the Financial Filing Auditor backend.
 *
 * The base URL is configurable at build time with `VITE_API_BASE_URL`. The
 * default (`/api`) is served by the Vite dev proxy in development and by the
 * same origin in production.
 *
 * The client automatically injects the JWT from localStorage and emits a
 * global unauthorized event when the backend rejects the token, so the auth
 * context can clear the stale session.
 */

export const AUTH_UNAUTHORIZED_EVENT = 'financial-auditor:unauthorized'

const env = import.meta.env || {}
const API_BASE_URL = (env.VITE_API_BASE_URL || '/api').replace(/\/+$/, '')

function buildErrorMessage(payload, fallback) {
  const detail = payload?.detail

  if (typeof detail === 'string' && detail.trim()) {
    return detail
  }

  if (Array.isArray(detail)) {
    const messages = detail
      .map((item) => {
        if (typeof item === 'string') return item
        const location = Array.isArray(item?.loc)
          ? item.loc.filter((part) => part !== 'body').join('.')
          : ''
        const message = item?.msg || JSON.stringify(item)
        return location ? `${location}: ${message}` : message
      })
      .filter(Boolean)

    if (messages.length > 0) {
      return messages.join('; ')
    }
  }

  if (detail && typeof detail === 'object') {
    return JSON.stringify(detail)
  }

  return fallback
}

function handleUnauthorized() {
  if (typeof window === 'undefined') return
  window.localStorage.removeItem('token')
  window.dispatchEvent(new Event(AUTH_UNAUTHORIZED_EVENT))
}

export async function request(endpoint, options = {}) {
  const token =
    typeof window !== 'undefined' ? window.localStorage.getItem('token') : null

  const headers = {
    ...(options.isFormData ? {} : { 'Content-Type': 'application/json' }),
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...options.headers,
  }

  let response
  try {
    response = await fetch(`${API_BASE_URL}${endpoint}`, {
      ...options,
      headers,
    })
  } catch {
    throw new Error(
      'Unable to reach the server. Please check your connection and try again.',
    )
  }

  if (response.status === 401) {
    handleUnauthorized()
  }

  if (!response.ok) {
    let payload = null
    try {
      payload = await response.json()
    } catch {
      // Response had no JSON body; fall back to the HTTP status text.
    }

    throw new Error(
      buildErrorMessage(
        payload,
        response.statusText || `Request failed with status ${response.status}`,
      ),
    )
  }

  // No-content responses (for example future DELETE endpoints).
  if (response.status === 204) {
    return null
  }

  const contentLength = response.headers?.get?.('content-length')
  if (contentLength === '0') {
    return null
  }

  const text = await response.text()
  if (!text) {
    return null
  }

  try {
    return JSON.parse(text)
  } catch {
    return text
  }
}

/**
 * Parses the download filename out of a `Content-Disposition` header.
 *
 * Supports both `filename="..."` and the RFC 5987 `filename*=UTF-8''...`
 * form, and falls back to a caller-supplied default.
 */
export function filenameFromDisposition(disposition, fallback) {
  if (!disposition) return fallback

  const encoded = /filename\*=UTF-8''([^;]+)/i.exec(disposition)
  if (encoded && encoded[1]) {
    try {
      return decodeURIComponent(encoded[1].trim())
    } catch {
      // Malformed percent-encoding: fall through to the plain filename.
    }
  }

  const plain = /filename="?([^";]+)"?/i.exec(disposition)
  if (plain && plain[1]) return plain[1].trim()

  return fallback
}

/**
 * Fetches a binary download (PDF/CSV) with the same auth and error handling as
 * `request`, and returns the blob plus the filename advertised by the server.
 */
export async function requestFile(endpoint, fallbackName = 'download') {
  const token =
    typeof window !== 'undefined' ? window.localStorage.getItem('token') : null

  let response
  try {
    response = await fetch(`${API_BASE_URL}${endpoint}`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    })
  } catch {
    throw new Error(
      'Unable to reach the server. Please check your connection and try again.',
    )
  }

  if (response.status === 401) {
    handleUnauthorized()
  }

  if (!response.ok) {
    let payload = null
    try {
      payload = await response.json()
    } catch {
      // Response had no JSON body; fall back to the HTTP status text.
    }

    throw new Error(
      buildErrorMessage(
        payload,
        response.statusText || `Request failed with status ${response.status}`,
      ),
    )
  }

  const blob = await response.blob()
  return {
    blob,
    filename: filenameFromDisposition(
      response.headers?.get?.('content-disposition'),
      fallbackName,
    ),
  }
}

export const api = {
  auth: {
    login: (email, password) =>
      request('/auth/login', {
        method: 'POST',
        body: JSON.stringify({ email, password }),
      }),
    register: (email, password, full_name) =>
      request('/auth/register', {
        method: 'POST',
        body: JSON.stringify({ email, password, full_name }),
      }),
    me: () => request('/auth/me'),
  },
  audit: {
    create: (ticker, year, filing_type = '10-K') =>
      request('/audit/create', {
        method: 'POST',
        body: JSON.stringify({ ticker, year: parseInt(year, 10), filing_type }),
      }),
    uploadPdf: (formData) =>
      request('/audit/upload-pdf', {
        method: 'POST',
        body: formData,
        isFormData: true,
      }),
    get: (id) => request(`/audit/${id}`),
    getSample: () => request('/audit/sample'),
    getLogs: (id) => request(`/audit/${id}/logs`),
    getXbrlReconciliation: (id) => request(`/audit/${id}/xbrl-reconciliation`),
    submitReview: (id, payload) =>
      request(`/audit/${id}/review`, {
        method: 'POST',
        body: JSON.stringify(payload),
      }),
    history: () => request('/audit/history'),
    exportPdf: (id) =>
      requestFile(
        `/audit/${id}/export/pdf`,
        `financial-audit-report-${id}.pdf`,
      ),
    exportCsv: (id) =>
      requestFile(
        `/audit/${id}/export/csv`,
        `financial-audit-metrics-${id}.csv`,
      ),
  },
}
