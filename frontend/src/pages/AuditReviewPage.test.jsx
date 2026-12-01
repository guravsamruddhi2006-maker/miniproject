import React from 'react'
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Routes, Route } from 'react-router-dom'
import AuditReviewPage from './AuditReviewPage'
import { api } from '../services/api'

vi.mock('../services/api', () => ({
  api: {
    audit: {
      get: vi.fn(),
      getSample: vi.fn(),
      getXbrlReconciliation: vi.fn(),
      submitReview: vi.fn(),
    },
  },
}))

const pendingAudit = {
  id: 5,
  ticker: 'AAPL',
  year: 2023,
  filing_type: '10-K',
  status: 'PENDING_REVIEW',
  requires_human_review: true,
  confidence_overall: 0.9,
  xbrl_accuracy: 98,
  document_filename: 'aapl-10k.pdf',
  document_page_count: 12,
  document_text_preview:
    'Total net sales were $383,285 million for fiscal 2023.',
  metrics: [
    {
      id: 1,
      name: 'Total Revenue',
      value: 383285000000,
      unit: 'USD',
      confidence_score: 0.96,
      source_snippet: 'Total net sales were $383,285 million.',
      status: 'AUTO_VERIFIED',
      validation_notes: null,
    },
    {
      id: 2,
      name: 'Net Income',
      value: 96995000000,
      unit: 'USD',
      confidence_score: 0.7,
      source_snippet: 'Net income was $96,995 million.',
      status: 'FLAGGED',
      validation_notes: 'Confidence below threshold',
    },
  ],
  logs: [
    {
      id: 1,
      action: 'AUDIT_CREATED',
      created_at: '2026-01-01T00:00:00',
    },
  ],
}

function renderReviewPage() {
  return render(
    <MemoryRouter initialEntries={['/audit/review?id=5']}>
      <Routes>
        <Route path="/audit/review" element={<AuditReviewPage />} />
        <Route path="/history" element={<div>History page</div>} />
        <Route path="/audit/new" element={<div>New audit page</div>} />
      </Routes>
    </MemoryRouter>,
  )
}

describe('AuditReviewPage', () => {
  beforeEach(() => {
    api.audit.get.mockResolvedValue(pendingAudit)
    api.audit.getXbrlReconciliation.mockResolvedValue({
      overall_accuracy_percentage: 98,
      items: [],
    })
  })

  it('loads the audit from the backend and approves with the correct payload', async () => {
    api.audit.submitReview.mockImplementation(async (id, payload) => ({
      ...pendingAudit,
      status: 'APPROVED',
      requires_human_review: false,
      metrics: pendingAudit.metrics.map((metric) => ({
        ...metric,
        status: 'APPROVED',
      })),
      logs: [
        ...pendingAudit.logs,
        { id: 2, action: 'AUDIT_APPROVED', created_at: '2026-01-01T00:01:00' },
      ],
    }))
    const user = userEvent.setup()

    renderReviewPage()

    expect(
      await screen.findByText(/Audit Review: AAPL \(2023 10-K\)/),
    ).toBeInTheDocument()
    expect(api.audit.get).toHaveBeenCalledWith('5')

    await user.click(
      screen.getByRole('button', { name: /approve & finalize/i }),
    )

    await waitFor(() =>
      expect(api.audit.submitReview).toHaveBeenCalledTimes(1),
    )
    const [id, payload] = api.audit.submitReview.mock.calls[0]
    expect(id).toBe(5)
    expect(payload.overall_decision).toBe('APPROVE')
    expect(payload.metric_updates).toHaveLength(2)
    expect(payload.metric_updates[0]).toEqual({
      metric_name: 'Total Revenue',
      decision: 'APPROVE',
      reviewer_notes: 'Verified by human reviewer',
    })
    expect(payload.metric_updates[0].corrected_value).toBeUndefined()
    expect(
      await screen.findByText(/Audit approved successfully/i),
    ).toBeInTheDocument()
  })

  it('rejects a filing with no metric corrections', async () => {
    api.audit.submitReview.mockImplementation(async () => ({
      ...pendingAudit,
      status: 'REJECTED',
      requires_human_review: false,
    }))
    const user = userEvent.setup()

    renderReviewPage()
    await screen.findByText(/Audit Review: AAPL/)

    await user.click(screen.getByRole('button', { name: /reject filing/i }))

    await waitFor(() =>
      expect(api.audit.submitReview).toHaveBeenCalledTimes(1),
    )
    const [, payload] = api.audit.submitReview.mock.calls[0]
    expect(payload.overall_decision).toBe('REJECT')
    expect(payload.metric_updates).toEqual([])
  })

  it('shows the Phase 2 authorization error when access is denied', async () => {
    api.audit.get.mockRejectedValue(
      new Error('You do not have permission to access this audit.'),
    )

    renderReviewPage()

    expect(await screen.findByText('Failed to Load Audit')).toBeInTheDocument()
    expect(
      screen.getByText('You do not have permission to access this audit.'),
    ).toBeInTheDocument()
  })

  it('shows the extracted document page count and text preview', async () => {
    renderReviewPage()

    expect(await screen.findByText('aapl-10k.pdf')).toBeInTheDocument()
    expect(screen.getByText('12 page(s)')).toBeInTheDocument()
    expect(
      screen.getAllByText(/Total net sales were \$383,285 million/).length,
    ).toBeGreaterThanOrEqual(2)
  })

  it('renders unavailable XBRL data as N/A instead of inventing accuracy', async () => {
    const unavailableReport = {
      overall_accuracy_percentage: null,
      total_metrics_compared: 0,
      matched_metrics_count: 0,
      items: [
        {
          metric_name: 'Total Revenue',
          extracted_value: 383_285_000_000,
          xbrl_value: null,
          difference: null,
          percentage_diff: null,
          variance_percentage: null,
          status: 'NO_XBRL_REFERENCE',
          verified: false,
          unit: 'USD',
        },
      ],
      itemized_reconciliation: [],
      data_available: false,
      source: 'UNAVAILABLE',
      unavailable_reason: 'SEC EDGAR rate limit reached (HTTP 429).',
    }
    api.audit.getXbrlReconciliation.mockResolvedValue(unavailableReport)
    const user = userEvent.setup()

    renderReviewPage()
    await screen.findByText(/Audit Review: AAPL/)

    await user.click(
      screen.getByRole('button', { name: /SEC XBRL Reconciliation/i }),
    )

    expect(await screen.findByText(/Overall Accuracy: N\/A/)).toBeInTheDocument()
    expect(
      screen.getByText(/SEC EDGAR rate limit reached \(HTTP 429\)/),
    ).toBeInTheDocument()
    expect(screen.getByText('NO_XBRL_REFERENCE')).toBeInTheDocument()
    expect(screen.getAllByText('N/A').length).toBeGreaterThanOrEqual(2)
  })
})
