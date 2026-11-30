import React from 'react'
import { describe, it, expect, vi } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Routes, Route } from 'react-router-dom'
import LoginPage from './LoginPage'
import { useAuth } from '../context/AuthContext'

vi.mock('../context/AuthContext', () => ({ useAuth: vi.fn() }))

function renderLoginPage() {
  return render(
    <MemoryRouter initialEntries={['/login']}>
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route path="/dashboard" element={<div>Dashboard home</div>} />
        <Route path="/register" element={<div>Register page</div>} />
      </Routes>
    </MemoryRouter>,
  )
}

describe('LoginPage', () => {
  it('submits credentials and navigates to the dashboard', async () => {
    const login = vi.fn().mockResolvedValue({})
    useAuth.mockReturnValue({ login })
    const user = userEvent.setup()

    renderLoginPage()
    await user.click(screen.getByRole('button', { name: /sign in/i }))

    await waitFor(() =>
      expect(login).toHaveBeenCalledWith(
        'auditor@example.com',
        'Password123!',
      ),
    )
    expect(await screen.findByText('Dashboard home')).toBeInTheDocument()
  })

  it('shows the backend error and stays on the login page', async () => {
    const login = vi
      .fn()
      .mockRejectedValue(new Error('Invalid email or password.'))
    useAuth.mockReturnValue({ login })
    const user = userEvent.setup()

    renderLoginPage()
    await user.click(screen.getByRole('button', { name: /sign in/i }))

    expect(
      await screen.findByText('Invalid email or password.'),
    ).toBeInTheDocument()
    expect(screen.queryByText('Dashboard home')).not.toBeInTheDocument()
  })

  it('fills the seeded demo credentials', async () => {
    useAuth.mockReturnValue({ login: vi.fn() })
    const user = userEvent.setup()

    renderLoginPage()
    await user.clear(screen.getByLabelText('Auditor Email'))
    await user.type(screen.getByLabelText('Auditor Email'), 'other@firm.com')
    await user.click(
      screen.getByRole('button', { name: /fill demo credentials/i }),
    )

    expect(screen.getByLabelText('Auditor Email')).toHaveValue(
      'auditor@example.com',
    )
    expect(screen.getByLabelText('Password')).toHaveValue('Password123!')
  })
})
