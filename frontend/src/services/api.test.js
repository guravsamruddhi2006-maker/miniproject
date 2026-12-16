import { describe, it, expect, vi } from 'vitest'
import { api, request, AUTH_UNAUTHORIZED_EVENT, filenameFromDisposition } from './api'

function makeResponse({
  status = 200,
  body = null,
  statusText = 'OK',
  headers = {},
} = {}) {
  const text =
    body === null ? '' : typeof body === 'string' ? body : JSON.stringify(body)

  return {
    ok: status >= 200 && status < 300,
    status,
    statusText,
    headers: {
      get: (name) => {
        if (headers[name] != null) return headers[name]
        if (name.toLowerCase() === 'content-length') return String(text.length)
        return null
      },
    },
    json: async () => {
      if (body === null) throw new Error('No JSON body')
      return body
    },
    text: async () => text,
  }
}

function stubFetch(response) {
  const fetchMock = vi.fn().mockResolvedValue(response)
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

function makeFileResponse({
  status = 200,
  headers = {},
  blob = new Blob(['file-bytes']),
} = {}) {
  const normalised = Object.fromEntries(
    Object.entries(headers).map(([key, value]) => [key.toLowerCase(), value]),
  )

  return {
    ok: status >= 200 && status < 300,
    status,
    statusText: status === 200 ? 'OK' : 'Error',
    headers: { get: (name) => normalised[String(name).toLowerCase()] ?? null },
    json: async () => {
      throw new Error('No JSON body')
    },
    blob: async () => blob,
  }
}

describe('api client', () => {
  it('sends the Bearer token and returns parsed JSON', async () => {
    localStorage.setItem('token', 'test-token')
    const fetchMock = stubFetch(makeResponse({ body: { email: 'a@b.com' } }))

    const result = await api.auth.me()

    expect(result).toEqual({ email: 'a@b.com' })
    expect(fetchMock).toHaveBeenCalledTimes(1)
    const [url, options] = fetchMock.mock.calls[0]
    expect(url).toBe('/api/auth/me')
    expect(options.headers.Authorization).toBe('Bearer test-token')
  })

  it('does not send an Authorization header without a token', async () => {
    const fetchMock = stubFetch(makeResponse({ body: [] }))

    await api.audit.history()

    const [, options] = fetchMock.mock.calls[0]
    expect(options.headers.Authorization).toBeUndefined()
  })

  it('formats FastAPI 422 validation errors into readable text', async () => {
    stubFetch(
      makeResponse({
        status: 422,
        statusText: 'Unprocessable Entity',
        body: {
          detail: [
            { loc: ['body', 'email'], msg: 'field required' },
            { loc: ['body', 'password'], msg: 'String should have at least 1 character' },
          ],
        },
      }),
    )

    await expect(api.auth.login('a@b.com', 'x')).rejects.toThrow(
      'email: field required; password: String should have at least 1 character',
    )
  })

  it('uses a string error detail from the backend', async () => {
    stubFetch(
      makeResponse({
        status: 400,
        statusText: 'Bad Request',
        body: { detail: 'A user with this email already exists.' },
      }),
    )

    await expect(
      api.auth.register('a@b.com', 'Password123!', 'Auditor'),
    ).rejects.toThrow('A user with this email already exists.')
  })

  it('clears the token and emits an unauthorized event on 401', async () => {
    localStorage.setItem('token', 'stale-token')
    const handler = vi.fn()
    window.addEventListener(AUTH_UNAUTHORIZED_EVENT, handler)
    stubFetch(
      makeResponse({
        status: 401,
        statusText: 'Unauthorized',
        body: { detail: 'Could not validate credentials.' },
      }),
    )

    await expect(api.auth.me()).rejects.toThrow('Could not validate credentials.')

    expect(localStorage.getItem('token')).toBeNull()
    expect(handler).toHaveBeenCalledTimes(1)
    window.removeEventListener(AUTH_UNAUTHORIZED_EVENT, handler)
  })

  it('returns null for 204 No Content', async () => {
    stubFetch(makeResponse({ status: 204, statusText: 'No Content', body: null }))

    await expect(request('/audit/1')).resolves.toBeNull()
  })

  it('returns null for an empty 200 response body', async () => {
    stubFetch(makeResponse({ body: '' }))

    await expect(request('/audit/history')).resolves.toBeNull()
  })

  it('normalises network failures', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')))

    await expect(api.audit.history()).rejects.toThrow(
      'Unable to reach the server. Please check your connection and try again.',
    )
  })

  it('does not send a role during public registration', async () => {
    const fetchMock = stubFetch(makeResponse({ status: 201, body: { id: 1 } }))

    await api.auth.register('new@auditor.com', 'Password123!', 'New Auditor')

    const [, options] = fetchMock.mock.calls[0]
    expect(JSON.parse(options.body)).toEqual({
      email: 'new@auditor.com',
      password: 'Password123!',
      full_name: 'New Auditor',
    })
  })

  it('sends the filing payload expected by POST /api/audit/create', async () => {
    const fetchMock = stubFetch(makeResponse({ status: 201, body: { id: 7 } }))

    await api.audit.create('AAPL', '2023', '10-K')

    const [url, options] = fetchMock.mock.calls[0]
    expect(url).toBe('/api/audit/create')
    expect(options.method).toBe('POST')
    expect(JSON.parse(options.body)).toEqual({
      ticker: 'AAPL',
      year: 2023,
      filing_type: '10-K',
    })
  })

  it('downloads the CSV export with the token and server filename', async () => {
    localStorage.setItem('token', 'test-token')
    const blob = new Blob(['Audit ID,Metric Name'])
    const fetchMock = stubFetch(
      makeFileResponse({
        headers: {
          'content-disposition':
            'attachment; filename="financial-audit-metrics-7-AAPL-2023.csv"',
        },
        blob,
      }),
    )

    const result = await api.audit.exportCsv(7)

    expect(fetchMock).toHaveBeenCalledTimes(1)
    const [url, options] = fetchMock.mock.calls[0]
    expect(url).toBe('/api/audit/7/export/csv')
    expect(options.headers.Authorization).toBe('Bearer test-token')
    expect(result.blob).toBe(blob)
    expect(result.filename).toBe('financial-audit-metrics-7-AAPL-2023.csv')
  })

  it('downloads the PDF export with the server filename', async () => {
    const fetchMock = stubFetch(
      makeFileResponse({
        headers: {
          'content-disposition':
            'attachment; filename="financial-audit-report-9-MSFT-2023-partial.pdf"',
        },
      }),
    )

    const result = await api.audit.exportPdf(9)

    expect(fetchMock.mock.calls[0][0]).toBe('/api/audit/9/export/pdf')
    expect(result.filename).toBe(
      'financial-audit-report-9-MSFT-2023-partial.pdf',
    )
  })

  it('falls back to a default filename when the header is missing', async () => {
    stubFetch(makeFileResponse())

    await expect(api.audit.exportPdf(4)).resolves.toMatchObject({
      filename: 'financial-audit-report-4.pdf',
    })
    await expect(api.audit.exportCsv(4)).resolves.toMatchObject({
      filename: 'financial-audit-metrics-4.csv',
    })
  })

  it('surfaces the backend reason when an export is refused', async () => {
    stubFetch(
      makeResponse({
        status: 409,
        statusText: 'Conflict',
        body: {
          detail:
            'Audit #3 is not approved yet (current status: PENDING_REVIEW). Only approved or completed audits can be exported.',
        },
      }),
    )

    await expect(api.audit.exportPdf(3)).rejects.toThrow(/not approved yet/)
  })

  it('parses both plain and RFC 5987 Content-Disposition filenames', () => {
    expect(
      filenameFromDisposition('attachment; filename="report.pdf"', 'fallback'),
    ).toBe('report.pdf')
    expect(
      filenameFromDisposition(
        "attachment; filename*=UTF-8''r%C3%A9sum%C3%A9.pdf",
        'fallback',
      ),
    ).toBe('résumé.pdf')
    expect(filenameFromDisposition(null, 'fallback')).toBe('fallback')
  })
})
