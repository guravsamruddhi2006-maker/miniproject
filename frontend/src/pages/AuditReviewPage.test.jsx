import React from 'react'
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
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
      exportPdf: vi.fn(),
      exportCsv: vi.fn(),
    },
  },
}))

vi.mock('../utils/download', () => ({ saveBlob: vi.fn() }))

import { saveBlob } from '../utils/download'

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

const approvedAudit = {
  ...pendingAudit,
  status: 'APPROVED',
  requires_human_review: false,
  reviewed_at: '2026-01-02T09:00:00+00:00',
  metrics: pendingAudit.metrics.map((metric) => ({
    ...metric,
    status: 'APPROVED',
  })),
}

describe('AuditReviewPage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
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

    // Approval is a final decision, so it is confirmed explicitly first.
    expect(
      await screen.findByRole('heading', { name: /confirm approval/i }),
    ).toBeInTheDocument()
    expect(api.audit.submitReview).not.toHaveBeenCalled()

    await user.click(
      screen.getByRole('button', { name: /confirm approval/i }),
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

    const confirm = await screen.findByRole('button', {
      name: /confirm rejection/i,
    })
    // A written reason is mandatory before the rejection can be submitted.
    expect(confirm).toBeDisabled()
    expect(api.audit.submitReview).not.toHaveBeenCalled()

    fireEvent.change(screen.getByLabelText(/rejection reason/i), {
      target: { value: 'Revenue line does not match the filed statement.' },
    })
    expect(confirm).toBeEnabled()
    await user.click(confirm)

    await waitFor(() =>
      expect(api.audit.submitReview).toHaveBeenCalledTimes(1),
    )
    const [, payload] = api.audit.submitReview.mock.calls[0]
    expect(payload.overall_decision).toBe('REJECT')
    expect(payload.metric_updates).toEqual([])
    expect(payload.comments).toBe(
      'Revenue line does not match the filed statement.',
    )
  })

  it('persists a corrected value with its reason before approval', async () => {
    api.audit.submitReview.mockImplementation(async (id, payload) => ({
      ...pendingAudit,
      metrics: pendingAudit.metrics.map((metric) =>
        metric.name === 'Net Income'
          ? {
              ...metric,
              value: 97000000000,
              original_value: 96995000000,
              status: 'MANUALLY_EDITED',
              validation_notes: 'Retyped from the income statement.',
            }
          : metric,
      ),
      logs: [
        ...pendingAudit.logs,
        {
          id: 2,
          action: 'METRIC_CORRECTED',
          metric_name: 'Net Income',
          created_at: '2026-01-01T00:01:00',
        },
      ],
    }))
    const user = userEvent.setup()

    renderReviewPage()
    await screen.findByText(/Audit Review: AAPL/)

    await user.click(
      screen.getAllByRole('button', { name: /modify/i })[1],
    )

    const valueInput = await screen.findByLabelText(/corrected value/i)
    fireEvent.change(valueInput, { target: { value: '97000000000' } })
    fireEvent.change(screen.getByLabelText(/reason for correction/i), {
      target: { value: 'Retyped from the income statement.' },
    })
    await user.click(
      screen.getByRole('button', { name: /save correction/i }),
    )

    await waitFor(() =>
      expect(api.audit.submitReview).toHaveBeenCalledTimes(1),
    )
    const [, payload] = api.audit.submitReview.mock.calls[0]
    expect(payload).toEqual({
      overall_decision: 'SAVE',
      metric_updates: [
        {
          metric_name: 'Net Income',
          decision: 'EDIT',
          corrected_value: 97000000000,
          reviewer_notes: 'Retyped from the income statement.',
        },
      ],
      comments: 'Auditor correction saved for review.',
    })

    // The filing remains pending and the original extraction stays visible.
    expect(
      await screen.findByText(/Correction for Net Income saved/i),
    ).toBeInTheDocument()
    expect(screen.getByText(/Original:/)).toBeInTheDocument()
  })

  it('shows the decision section and requires a reason to reject', async () => {
    const user = userEvent.setup()
    renderReviewPage()
    await screen.findByText(/Audit Review: AAPL/)

    await user.click(
      screen.getByRole('button', { name: /D\. Auditor Decision/i }),
    )

    expect(
      screen.getByRole('heading', { name: /D\. Auditor Decision/i }),
    ).toBeInTheDocument()
    expect(
      screen.getByText(/No filing is approved automatically/i),
    ).toBeInTheDocument()
    expect(
      screen.getByRole('button', { name: /save corrections/i }),
    ).toBeInTheDocument()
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

  it('separates extraction, external verification and reconciliation into distinct sections', async () => {
    const user = userEvent.setup()
    renderReviewPage()
    await screen.findByText(/Audit Review: AAPL/)

    // Extraction is the default section and preserves every extracted value.
    expect(
      screen.getByRole('button', { name: /A\. Extraction Results \(2\)/i }),
    ).toBeInTheDocument()
    expect(screen.getAllByText(/Extraction confidence:/).length).toBeGreaterThanOrEqual(1)
    expect(
      screen.getByText(/financial-correctness score and does not depend/i),
    ).toBeInTheDocument()
    expect(screen.getByText('Total Revenue')).toBeInTheDocument()

    await user.click(
      screen.getByRole('button', { name: /B\. External Verification/i }),
    )
    expect(
      (await screen.findAllByText(/No verified SEC reference/i)).length,
    ).toBeGreaterThanOrEqual(1)

    await user.click(
      screen.getByRole('button', { name: /C\. Financial Reconciliation/i }),
    )
    expect(
      screen.getByText(/Accuracy: not calculated/i),
    ).toBeInTheDocument()
  })

  it('shows unavailable reconciliation without inventing an accuracy percentage', async () => {
    const unavailableReport = {
      overall_accuracy_percentage: null,
      total_metrics_compared: 0,
      matched_metrics_count: 0,
      comparison_allowed: false,
      comparison_status: 'NOT_COMPARABLE',
      verification_status: 'UNAVAILABLE',
      items: [
        {
          metric_name: 'Total Revenue',
          extracted_value: 383_285_000_000,
          xbrl_value: null,
          difference: null,
          percentage_diff: null,
          variance_percentage: null,
          status: 'NOT_COMPARABLE',
          verified: false,
          unit: 'USD',
          comparable: false,
          reason:
            'No SEC ticker, CIK, or verified company name could be identified in the document.',
        },
      ],
      itemized_reconciliation: [],
      data_available: false,
      source: 'UNAVAILABLE',
      unavailable_reason:
        'No SEC ticker, CIK, or verified company name could be identified in the document.',
    }
    api.audit.getXbrlReconciliation.mockResolvedValue(unavailableReport)
    const user = userEvent.setup()

    renderReviewPage()
    await screen.findByText(/Audit Review: AAPL/)

    await user.click(
      screen.getByRole('button', { name: /C\. Financial Reconciliation/i }),
    )

    expect(
      await screen.findByText(/Financial reconciliation not performed/i),
    ).toBeInTheDocument()
    expect(
      screen.getAllByText(/No SEC ticker, CIK, or verified company name/i).length,
    ).toBeGreaterThanOrEqual(1)
    expect(screen.getByText('NOT_COMPARABLE')).toBeInTheDocument()
    expect(screen.getByText('Not scored')).toBeInTheDocument()
    // A missing reference must never be rendered as 0% or "N/A" accuracy.
    expect(screen.queryByText(/Overall Accuracy/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/^0%$/)).not.toBeInTheDocument()
  })

  it('keeps extraction confidence visible when SEC verification is unavailable', async () => {
    api.audit.getXbrlReconciliation.mockResolvedValue({
      overall_accuracy_percentage: null,
      comparison_allowed: false,
      comparison_status: 'NOT_COMPARABLE',
      verification_status: 'UNAVAILABLE',
      items: [],
      data_available: false,
      unavailable_reason:
        'No SEC ticker, CIK, or verified company name could be identified in the document.',
    })

    renderReviewPage()
    await screen.findByText(/Audit Review: AAPL/)

    expect(screen.getAllByText(/Extraction confidence: 90%/).length).toBeGreaterThanOrEqual(1)
    expect(
      screen.getByText(/SEC verification: Not comparable/i),
    ).toBeInTheDocument()
  })

  it('shows a verified SEC reference and accuracy only when the comparison is genuine', async () => {
    api.audit.get.mockResolvedValue({
      ...pendingAudit,
      document_identity: {
        company_name: 'Apple Inc.',
        reporting_year: 2023,
        period_end: '2023-09-30',
        currency: 'USD',
        reference_ticker: 'AAPL',
        reference_year: 2023,
        reference_cik: '0000320193',
        reference_company: 'Apple Inc.',
        comparison_allowed: true,
      },
    })
    api.audit.getXbrlReconciliation.mockResolvedValue({
      overall_accuracy_percentage: 100,
      total_metrics_compared: 1,
      comparison_allowed: true,
      comparison_status: 'AVAILABLE',
      verification_status: 'VERIFIED',
      reference_ticker: 'AAPL',
      reference_year: 2023,
      reference_cik: '0000320193',
      reference_company: 'Apple Inc.',
      reference_company_official: 'Apple Inc.',
      reference_period_end: '2023-09-30',
      reference_source: 'COMPANY_NAME_MATCH',
      items: [
        {
          metric_name: 'Total Revenue',
          extracted_value: 383_285_000_000,
          xbrl_value: 383_285_000_000,
          percentage_diff: 0,
          status: 'EXACT_MATCH',
          verified: true,
          comparable: true,
          unit: 'USD',
          reference_period_end: '2023-09-30',
          fact_type: 'duration',
        },
      ],
      data_available: true,
    })
    const user = userEvent.setup()

    renderReviewPage()
    await screen.findByText(/Audit Review: Apple Inc\./)

    await user.click(
      screen.getByRole('button', { name: /C\. Financial Reconciliation/i }),
    )
    expect(await screen.findByText(/Overall Accuracy: 100%/)).toBeInTheDocument()
    expect(screen.getByText(/SEC period end: 2023-09-30/)).toBeInTheDocument()
  })

  it('hides the export options until the audit is approved', async () => {
    renderReviewPage()
    await screen.findByText(/Audit Review: AAPL/)

    expect(screen.queryByRole('button', { name: /download pdf/i })).toBeNull()
    expect(screen.queryByRole('button', { name: /download csv/i })).toBeNull()
  })

  it('downloads the approved PDF report with the server filename', async () => {
    api.audit.get.mockResolvedValue(approvedAudit)
    api.audit.exportPdf.mockResolvedValue({
      blob: new Blob(['%PDF-1.4']),
      filename: 'financial-audit-report-5-AAPL-2023.pdf',
    })
    const user = userEvent.setup()

    renderReviewPage()
    await screen.findByText(/Audit Review: AAPL/)
    expect(
      screen.getByText(/All 2 approved metrics will be exported/i),
    ).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /download pdf/i }))

    await waitFor(() => expect(api.audit.exportPdf).toHaveBeenCalledWith(5))
    expect(saveBlob).toHaveBeenCalledWith(
      expect.any(Blob),
      'financial-audit-report-5-AAPL-2023.pdf',
    )
  })

  it('downloads the approved CSV report', async () => {
    api.audit.get.mockResolvedValue(approvedAudit)
    api.audit.exportCsv.mockResolvedValue({
      blob: new Blob(['Audit ID,Metric Name']),
      filename: 'financial-audit-metrics-5-AAPL-2023.csv',
    })
    const user = userEvent.setup()

    renderReviewPage()
    await screen.findByText(/Audit Review: AAPL/)

    await user.click(screen.getByRole('button', { name: /download csv/i }))

    await waitFor(() => expect(api.audit.exportCsv).toHaveBeenCalledWith(5))
    expect(saveBlob).toHaveBeenCalledWith(
      expect.any(Blob),
      'financial-audit-metrics-5-AAPL-2023.csv',
    )
  })

  it('labels a partially approved audit before export', async () => {
    api.audit.get.mockResolvedValue({
      ...approvedAudit,
      metrics: [
        approvedAudit.metrics[0],
        { ...approvedAudit.metrics[1], status: 'FLAGGED' },
      ],
    })

    renderReviewPage()
    await screen.findByText(/Audit Review: AAPL/)

    expect(
      screen.getByText(/Partially approved: 1 of 2 metrics/i),
    ).toBeInTheDocument()
  })

  it('shows the verified SEC identity in External Verification', async () => {
    api.audit.get.mockResolvedValue({
      ...pendingAudit,
      ticker: 'MSFT',
      year: 2025,
      document_identity: {
        company_name: 'MICROSOFT CORPORATION',
        reporting_year: 2025,
        period_end: '2025-06-30',
        currency: 'USD',
        reference_ticker: 'MSFT',
        reference_cik: '0000789019',
        comparison_allowed: true,
      },
    })
    api.audit.getXbrlReconciliation.mockResolvedValue({
      overall_accuracy_percentage: 100,
      total_metrics_compared: 9,
      accuracy_method: 'mean_of_per_metric_scores_v1',
      comparison_allowed: true,
      comparison_status: 'AVAILABLE',
      verification_status: 'VERIFIED',
      verification_source: 'SEC_EDGAR',
      source: 'SEC_EDGAR_LIVE',
      reference_ticker: 'MSFT',
      reference_year: 2025,
      reference_cik: '0000789019',
      reference_company: 'Microsoft Corporation',
      reference_company_official: 'MICROSOFT CORP',
      reference_period_end: '2025-06-30',
      reference_source: 'DOCUMENT_CIK',
      document_company_name: 'MICROSOFT CORPORATION',
      items: [],
      data_available: true,
    })
    const user = userEvent.setup()

    renderReviewPage()
    await screen.findByText(/Audit Review: MICROSOFT CORPORATION/)

    await user.click(
      screen.getByRole('button', { name: /B\. External Verification/i }),
    )
    expect((await screen.findAllByText('MICROSOFT CORP')).length).toBeGreaterThanOrEqual(1)
    expect(screen.getByText('0000789019')).toBeInTheDocument()
    expect(
      screen.getByText('SEC EDGAR (live company facts API)'),
    ).toBeInTheDocument()
    expect(screen.getAllByText('Verified').length).toBeGreaterThanOrEqual(1)
    expect(screen.getByText('DOCUMENT_CIK')).toBeInTheDocument()
  })

  it('shows the actual error when the reconciliation service cannot be loaded', async () => {
    api.audit.getXbrlReconciliation.mockRejectedValue(
      new Error('Reconciliation service temporarily unavailable.'),
    )
    const user = userEvent.setup()

    renderReviewPage()
    await screen.findByText(/Audit Review: AAPL/)

    await user.click(
      screen.getByRole('button', { name: /B\. External Verification/i }),
    )
    expect(
      await screen.findByText(/External verification could not be loaded/i),
    ).toBeInTheDocument()
    expect(
      screen.getAllByText(/Reconciliation service temporarily unavailable/i)
        .length,
    ).toBeGreaterThanOrEqual(1)

    await user.click(
      screen.getByRole('button', { name: /C\. Financial Reconciliation/i }),
    )
    expect(
      screen.getByText(/Reconciliation could not be loaded/i),
    ).toBeInTheDocument()
    expect(screen.getByText(/Accuracy: not calculated/i)).toBeInTheDocument()
  })
})
