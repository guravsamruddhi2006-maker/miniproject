import React from 'react'
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { renderHook, act, waitFor } from '@testing-library/react'
import { AuthProvider, useAuth } from './AuthContext'
import { api, AUTH_UNAUTHORIZED_EVENT } from '../services/api'

vi.mock('../services/api', () => ({
  AUTH_UNAUTHORIZED_EVENT: 'financial-auditor:unauthorized',
  api: {
    auth: {
      login: vi.fn(),
      register: vi.fn(),
      me: vi.fn(),
    },
    audit: {},
  },
}))

const wrapper = ({ children }) => <AuthProvider>{children}</AuthProvider>

const auditor = {
  id: 1,
  email: 'auditor@example.com',
  full_name: 'Lead Auditor',
  role: 'auditor',
}

describe('AuthContext', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    localStorage.clear()
  })

  it('restores a saved session from /auth/me on refresh', async () => {
    localStorage.setItem('token', 'saved-token')
    api.auth.me.mockResolvedValue(auditor)

    const { result } = renderHook(() => useAuth(), { wrapper })

    await waitFor(() => expect(result.current.loading).toBe(false))
    expect(api.auth.me).toHaveBeenCalledTimes(1)
    expect(result.current.user).toEqual(auditor)
    expect(result.current.isAuthenticated).toBe(true)
  })

  it('finishes loading with no session when no token is stored', async () => {
    const { result } = renderHook(() => useAuth(), { wrapper })

    await waitFor(() => expect(result.current.loading).toBe(false))
    expect(result.current.user).toBeNull()
    expect(result.current.token).toBeNull()
    expect(result.current.isAuthenticated).toBe(false)
    expect(api.auth.me).not.toHaveBeenCalled()
  })

  it('clears an invalid saved token', async () => {
    localStorage.setItem('token', 'expired-token')
    api.auth.me.mockRejectedValue(new Error('Could not validate credentials.'))

    const { result } = renderHook(() => useAuth(), { wrapper })

    await waitFor(() => expect(result.current.loading).toBe(false))
    expect(localStorage.getItem('token')).toBeNull()
    expect(result.current.token).toBeNull()
    expect(result.current.user).toBeNull()
  })

  it('stores the token and loads the profile on login', async () => {
    const { result } = renderHook(() => useAuth(), { wrapper })
    await waitFor(() => expect(result.current.loading).toBe(false))

    api.auth.login.mockResolvedValue({ access_token: 'new-token' })
    api.auth.me.mockResolvedValue(auditor)

    await act(async () => {
      await result.current.login('auditor@example.com', 'Password123!')
    })

    expect(api.auth.login).toHaveBeenCalledWith(
      'auditor@example.com',
      'Password123!',
    )
    expect(localStorage.getItem('token')).toBe('new-token')
    expect(result.current.token).toBe('new-token')
    expect(result.current.user).toEqual(auditor)
    expect(result.current.isAuthenticated).toBe(true)
  })

  it('clears the token when the profile cannot be loaded after login', async () => {
    const { result } = renderHook(() => useAuth(), { wrapper })
    await waitFor(() => expect(result.current.loading).toBe(false))

    api.auth.login.mockResolvedValue({ access_token: 'new-token' })
    api.auth.me.mockRejectedValue(new Error('Profile unavailable'))

    let caught = null
    await act(async () => {
      try {
        await result.current.login('auditor@example.com', 'Password123!')
      } catch (err) {
        caught = err
      }
    })

    expect(caught?.message).toBe('Profile unavailable')
    expect(localStorage.getItem('token')).toBeNull()
    expect(result.current.user).toBeNull()
  })

  it('registers then logs in without sending a privileged role', async () => {
    const { result } = renderHook(() => useAuth(), { wrapper })
    await waitFor(() => expect(result.current.loading).toBe(false))

    api.auth.register.mockResolvedValue({ id: 1 })
    api.auth.login.mockResolvedValue({ access_token: 'registered-token' })
    api.auth.me.mockResolvedValue(auditor)

    await act(async () => {
      await result.current.register(
        'auditor@example.com',
        'Password123!',
        'Lead Auditor',
      )
    })

    expect(api.auth.register).toHaveBeenCalledWith(
      'auditor@example.com',
      'Password123!',
      'Lead Auditor',
    )
    expect(localStorage.getItem('token')).toBe('registered-token')
    expect(result.current.user).toEqual(auditor)
  })

  it('logout clears the token and user', async () => {
    localStorage.setItem('token', 'saved-token')
    api.auth.me.mockResolvedValue(auditor)

    const { result } = renderHook(() => useAuth(), { wrapper })
    await waitFor(() => expect(result.current.loading).toBe(false))

    act(() => {
      result.current.logout()
    })

    expect(localStorage.getItem('token')).toBeNull()
    expect(result.current.token).toBeNull()
    expect(result.current.user).toBeNull()
    expect(result.current.isAuthenticated).toBe(false)
  })

  it('clears the session when any API request reports 401', async () => {
    localStorage.setItem('token', 'saved-token')
    api.auth.me.mockResolvedValue(auditor)

    const { result } = renderHook(() => useAuth(), { wrapper })
    await waitFor(() => expect(result.current.loading).toBe(false))

    act(() => {
      window.dispatchEvent(new Event(AUTH_UNAUTHORIZED_EVENT))
    })

    expect(localStorage.getItem('token')).toBeNull()
    expect(result.current.user).toBeNull()
  })
})
