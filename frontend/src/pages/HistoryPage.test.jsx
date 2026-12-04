import React from 'react'
import { describe, it, expect, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import HistoryPage from './HistoryPage'
import { api } from '../services/api'

vi.mock('../services/api', () => ({
  api: { audit: { history: vi.fn() } },
}))

function renderHistoryPage() {
  return render(
    <MemoryRouter>
      <HistoryPage />
    </MemoryRouter>,
  )
}

const audit = {
  id: 11,
  ticker: 'AAPL',
  year: 2023,
  filing_type: '10-K',
  status: 'PENDING_REVIEW',
  confidence_overall: 0.86,
  xbrl_accuracy: 98,
  metrics: new Array(8).fill({ name: 'Metric' }),
}

describe('HistoryPage', () => {
  it('renders backend audit records', async () => {
    api.audit.history.mockResolvedValue([audit])

    renderHistoryPage()

    expect(await screen.findByText('AAPL (10-K)')).toBeInTheDocument()
    expect(screen.getByText('Pending Review')).toBeInTheDocument()
    expect(screen.getByText('8 metrics')).toBeInTheDocument()
    expect(screen.getByText('86%')).toBeInTheDocument()
  })

  it('shows the empty state for a new auditor', async () => {
    api.audit.history.mockResolvedValue([])

    renderHistoryPage()

    expect(
      await screen.findByText(/No financial filings have been audited yet/i),
    ).toBeInTheDocument()
  })

  it('renders one consistent label for every supported status', async () => {
    api.audit.history.mockResolvedValue([
      { ...audit, id: 1, status: 'APPROVED' },
      { ...audit, id: 2, status: 'COMPLETED' },
      { ...audit, id: 3, status: 'PENDING_REVIEW' },
      { ...audit, id: 4, status: 'REJECTED' },
    ])

    renderHistoryPage()

    expect(await screen.findByText('Approved')).toBeInTheDocument()
    expect(screen.getByText('Completed')).toBeInTheDocument()
    expect(screen.getByText('Pending Review')).toBeInTheDocument()
    expect(screen.getByText('Rejected')).toBeInTheDocument()
  })

  it('shows an error with a retry action', async () => {
    api.audit.history.mockRejectedValue(new Error('History failed'))

    renderHistoryPage()

    expect(await screen.findByText('History failed')).toBeInTheDocument()
    expect(
      screen.getByRole('button', { name: /retry/i }),
    ).toBeInTheDocument()
  })
})
