import React from 'react'
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Routes, Route } from 'react-router-dom'
import AuditNewPage from './AuditNewPage'
import { api } from '../services/api'

vi.mock('../services/api', () => ({
  api: {
    audit: {
      create: vi.fn(),
      uploadPdf: vi.fn(),
    },
  },
}))

function renderPage() {
  return render(
    <MemoryRouter initialEntries={['/audit/new']}>
      <Routes>
        <Route path="/audit/new" element={<AuditNewPage />} />
        <Route path="/audit/review" element={<div>Review page</div>} />
      </Routes>
    </MemoryRouter>,
  )
}

describe('AuditNewPage intake separation', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    api.audit.create.mockResolvedValue({ id: 7 })
    api.audit.uploadPdf.mockResolvedValue({ id: 42 })
  })

  it('keeps all Direct EDGAR company and year options', async () => {
    const user = userEvent.setup()
    renderPage()

    expect(screen.getByText('Apple Inc.')).toBeInTheDocument()
    expect(screen.getByText('Microsoft Corp.')).toBeInTheDocument()
    expect(screen.getByText('Tesla, Inc.')).toBeInTheDocument()
    expect(screen.getByText('NVIDIA Corp.')).toBeInTheDocument()
    expect(
      screen.getByPlaceholderText(/Or enter any ticker/i),
    ).toBeInTheDocument()
    expect(screen.getByText('Fiscal Year')).toBeInTheDocument()

    await user.click(screen.getByText('NVIDIA Corp.'))
    expect(screen.getByPlaceholderText(/Or enter any ticker/i)).toHaveValue(
      'NVDA',
    )
    expect(screen.getByDisplayValue('2024 (Annual 10-K)')).toBeInTheDocument()
  })

  it('removes all company and year controls from the PDF upload tab', async () => {
    const user = userEvent.setup()
    renderPage()

    await user.click(
      screen.getByRole('button', { name: /2\. Upload PDF Report/i }),
    )

    expect(screen.queryByText('Apple Inc.')).toBeNull()
    expect(screen.queryByText('Microsoft Corp.')).toBeNull()
    expect(screen.queryByText('Tesla, Inc.')).toBeNull()
    expect(screen.queryByText('NVIDIA Corp.')).toBeNull()
    expect(screen.queryByText('Company Information')).toBeNull()
    expect(screen.queryByText('Fiscal Year')).toBeNull()
    expect(
      screen.queryByPlaceholderText(/Or enter any ticker/i),
    ).toBeNull()
    expect(document.querySelector('#pdf-upload')).toBeInTheDocument()
    expect(screen.getByText('Filing Type')).toBeInTheDocument()
  })

  it('does not inherit ticker or year when switching to the upload tab', async () => {
    const user = userEvent.setup()
    renderPage()

    const tickerInput = screen.getByPlaceholderText(/Or enter any ticker/i)
    await user.clear(tickerInput)
    await user.type(tickerInput, 'TSLA')

    await user.click(
      screen.getByRole('button', { name: /2\. Upload PDF Report/i }),
    )
    expect(
      screen.queryByPlaceholderText(/Or enter any ticker/i),
    ).toBeNull()
    expect(screen.queryByText('Fiscal Year')).toBeNull()

    await user.click(
      screen.getByRole('button', { name: /1\. Direct EDGAR/i }),
    )
    expect(screen.getByPlaceholderText(/Or enter any ticker/i)).toHaveValue(
      'TSLA',
    )
  })

  it('uploads only the file and filing type, with no hidden ticker or year', async () => {
    const user = userEvent.setup()
    renderPage()

    await user.click(
      screen.getByRole('button', { name: /2\. Upload PDF Report/i }),
    )

    const file = new File(['%PDF-1.4'], 'northstar-fy2025.pdf', {
      type: 'application/pdf',
    })
    const input = document.querySelector('#pdf-upload')
    await user.upload(input, file)
    expect(await screen.findByText('northstar-fy2025.pdf')).toBeInTheDocument()

    await user.click(
      screen.getByRole('button', { name: /Process Document & Run Audit/i }),
    )

    await waitFor(() => expect(api.audit.uploadPdf).toHaveBeenCalledTimes(1))
    const formData = api.audit.uploadPdf.mock.calls[0][0]
    expect(formData.get('file')).toBe(file)
    expect(formData.get('filing_type')).toBe('10-K')
    expect(formData.has('ticker')).toBe(false)
    expect(formData.has('year')).toBe(false)

    expect(await screen.findByText('Review page')).toBeInTheDocument()
    expect(api.audit.create).not.toHaveBeenCalled()
  })

  it('submits the Direct EDGAR payload with ticker, year, and filing type', async () => {
    const user = userEvent.setup()
    renderPage()

    await user.click(screen.getByText('Microsoft Corp.'))
    await user.click(
      screen.getByRole('button', { name: /Launch Agent Audit/i }),
    )

    await waitFor(() => expect(api.audit.create).toHaveBeenCalledTimes(1))
    expect(api.audit.create).toHaveBeenCalledWith('MSFT', '2023', '10-K')
    expect(api.audit.uploadPdf).not.toHaveBeenCalled()
    expect(await screen.findByText('Review page')).toBeInTheDocument()
  })
})
