import React from 'react'
import { describe, it, expect, vi } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Routes, Route } from 'react-router-dom'
import RegisterPage from './RegisterPage'
import { useAuth } from '../context/AuthContext'

vi.mock('../context/AuthContext', () => ({ useAuth: vi.fn() }))

function renderRegisterPage() {
  return render(
    <MemoryRouter initialEntries={['/register']}>
      <Routes>
        <Route path="/register" element={<RegisterPage />} />
        <Route path="/dashboard" element={<div>Dashboard home</div>} />
        <Route path="/login" element={<div>Login page</div>} />
      </Routes>
    </MemoryRouter>,
  )
}

async function fillAndSubmit(user) {
  await user.type(screen.getByLabelText('Full Name'), 'New Auditor')
  await user.type(screen.getByLabelText('Email address'), 'new@auditor.com')
  await user.type(screen.getByLabelText('Password'), 'Password123!')
  await user.click(screen.getByRole('button', { name: /register account/i }))
}

describe('RegisterPage', () => {
  it('registers then navigates to the dashboard', async () => {
    const register = vi.fn().mockResolvedValue({})
    useAuth.mockReturnValue({ register })
    const user = userEvent.setup()

    renderRegisterPage()
    await fillAndSubmit(user)

    await waitFor(() =>
      expect(register).toHaveBeenCalledWith(
        'new@auditor.com',
        'Password123!',
        'New Auditor',
      ),
    )
    expect(await screen.findByText('Dashboard home')).toBeInTheDocument()
  })

  it('shows a duplicate-email error from the backend', async () => {
    const register = vi
      .fn()
      .mockRejectedValue(
        new Error('A user with this email already exists.'),
      )
    useAuth.mockReturnValue({ register })
    const user = userEvent.setup()

    renderRegisterPage()
    await fillAndSubmit(user)

    expect(
      await screen.findByText('A user with this email already exists.'),
    ).toBeInTheDocument()
    expect(screen.queryByText('Dashboard home')).not.toBeInTheDocument()
  })
})
