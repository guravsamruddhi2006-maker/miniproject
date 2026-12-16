import React from 'react'
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import DashboardPage from './DashboardPage'
import { api } from '../services/api'
import { useAuth } from '../context/AuthContext'

vi.mock('../context/AuthContext', () => ({ useAuth: vi.fn() }))
vi.mock('../services/api', () => ({
  api: { audit: { history: vi.fn() } },
}))

function renderDashboard() {
  return render(
    <MemoryRouter>
      <DashboardPage />
    </MemoryRouter>,
  )
}

describe('DashboardPage', () => {
  beforeEach(() => {
    useAuth.mockReturnValue({
      user: { full_name: 'Lead Auditor', role: 'auditor' },
    })
  })

  it('renders backend-derived summary statistics and recent filings', async () => {
    api.audit.history.mockResolvedValue([
      {
        id: 1,
        ticker: 'AAPL',
        year: 2023,
        filing_type: '10-K',
        status: 'PENDING_REVIEW',
        confidence_overall: 0.9,
        xbrl_accuracy: 90,
      },
      {
        id: 2,
        ticker: 'MSFT',
        year: 2023,
        filing_type: '10-K',
        status: 'APPROVED',
        confidence_overall: 0.8,
        xbrl_accuracy: 100,
      },
      {
        id: 3,
        ticker: 'TSLA',
        year: 2023,
        filing_type: '10-K',
        status: 'REJECTED',
        confidence_overall: 0.8,
      },
    ])

    renderDashboard()

    expect(await screen.findByText('AAPL (2023 10-K)')).toBeInTheDocument()
    expect(screen.getByText('MSFT (2023 10-K)')).toBeInTheDocument()
    expect(screen.getByText('View All (3)')).toBeInTheDocument()
    expect(screen.getByText('95.0%')).toBeInTheDocument()
    expect(screen.getByText('Status: Pending Review')).toBeInTheDocument()
    expect(
      screen.getByText('Pending Human Review').parentElement,
    ).toHaveTextContent('1')
    expect(screen.getByText(/Awaiting auditor action/i)).toBeInTheDocument()
    expect(
      screen.getByText('Approved & Finalized').parentElement,
    ).toHaveTextContent('1')
    expect(
      screen.getByText('Rejected & Finalized').parentElement,
    ).toHaveTextContent('1')
  })

  it('shows an error with a retry action when history fails', async () => {
    api.audit.history.mockRejectedValue(new Error('Backend unavailable'))
    renderDashboard()

    expect(await screen.findByText('Backend unavailable')).toBeInTheDocument()
    expect(
      screen.getByRole('button', { name: /retry/i }),
    ).toBeInTheDocument()
  })

  it('excludes unavailable and legacy placeholder accuracy from the average', async () => {
    api.audit.history.mockResolvedValue([
      {
        id: 1,
        ticker: 'AAPL',
        year: 2023,
        filing_type: '10-K',
        status: 'APPROVED',
        confidence_overall: 0.9,
        xbrl_accuracy: 100,
      },
      {
        id: 2,
        ticker: 'MSFT',
        year: 2023,
        filing_type: '10-K',
        status: 'PENDING_REVIEW',
        confidence_overall: 0.9,
        xbrl_accuracy: 94,
      },
      {
        id: 3,
        ticker: 'TSLA',
        year: 2023,
        filing_type: '10-K',
        status: 'COMPLETED',
        confidence_overall: 0.9,
        xbrl_accuracy: null,
      },
    ])

    renderDashboard()

    // Only the two genuine reconciliations (100 and 94) contribute.
    expect(await screen.findByText('97.0%')).toBeInTheDocument()
  })

  it('shows the empty state when the user has no audits', async () => {
    api.audit.history.mockResolvedValue([])

    renderDashboard()

    expect(
      await screen.findByText(/No audits recorded yet/i),
    ).toBeInTheDocument()
  })
})
