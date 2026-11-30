import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from 'react'
import { api, AUTH_UNAUTHORIZED_EVENT } from '../services/api'

const AuthContext = createContext(null)

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  const [token, setToken] = useState(() => localStorage.getItem('token') || null)
  const [loading, setLoading] = useState(true)

  const clearSession = useCallback(() => {
    localStorage.removeItem('token')
    setToken(null)
    setUser(null)
  }, [])

  // Any API request that receives a 401 clears the stale local session.
  useEffect(() => {
    const handleUnauthorized = () => clearSession()
    window.addEventListener(AUTH_UNAUTHORIZED_EVENT, handleUnauthorized)
    return () =>
      window.removeEventListener(AUTH_UNAUTHORIZED_EVENT, handleUnauthorized)
  }, [clearSession])

  // Restore an existing session on page refresh by validating the token.
  useEffect(() => {
    let cancelled = false

    async function loadUser() {
      const savedToken = localStorage.getItem('token')
      if (!savedToken) {
        setLoading(false)
        return
      }

      try {
        const profile = await api.auth.me()
        if (!cancelled) {
          setUser(profile)
        }
      } catch {
        if (!cancelled) {
          clearSession()
        }
      } finally {
        if (!cancelled) {
          setLoading(false)
        }
      }
    }

    loadUser()
    return () => {
      cancelled = true
    }
  }, [clearSession])

  const login = useCallback(
    async (email, password) => {
      const data = await api.auth.login(email, password)
      localStorage.setItem('token', data.access_token)
      setToken(data.access_token)

      try {
        const profile = await api.auth.me()
        setUser(profile)
      } catch (err) {
        clearSession()
        throw err
      }

      return data
    },
    [clearSession],
  )

  const register = useCallback(
    async (email, password, full_name) => {
      await api.auth.register(email, password, full_name)
      return login(email, password)
    },
    [login],
  )

  const logout = useCallback(() => {
    clearSession()
  }, [clearSession])

  const value = useMemo(
    () => ({
      user,
      token,
      isAuthenticated: !!token,
      loading,
      login,
      register,
      logout,
    }),
    [user, token, loading, login, register, logout],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth() {
  const context = useContext(AuthContext)
  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider')
  }
  return context
}
