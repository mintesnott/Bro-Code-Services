import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react'
import { apiRequest } from '../api/client'
import type { Admin, LoginResponse } from '../types/auth'

interface AuthContextValue {
  admin: Admin | null
  token: string | null
  loading: boolean
  login: (email: string, password: string) => Promise<void>
  logout: () => void
}

const TOKEN_KEY = 'bro-code-admin-token'

const AuthContext = createContext<AuthContextValue | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [token, setToken] = useState<string | null>(
    () => sessionStorage.getItem(TOKEN_KEY),
  )
  const [admin, setAdmin] = useState<Admin | null>(null)
  const [loading, setLoading] = useState(true)

  const logout = useCallback(() => {
    sessionStorage.removeItem(TOKEN_KEY)
    setToken(null)
    setAdmin(null)
  }, [])

  const loadAdmin = useCallback(async (accessToken: string) => {
    const currentAdmin = await apiRequest<Admin>('/auth/me', {}, accessToken)
    setAdmin(currentAdmin)
  }, [])

  useEffect(() => {
    let active = true

    async function restoreSession() {
      if (!token) {
        setLoading(false)
        return
      }

      try {
        const currentAdmin = await apiRequest<Admin>('/auth/me', {}, token)
        if (active) setAdmin(currentAdmin)
      } catch {
        if (active) {
          sessionStorage.removeItem(TOKEN_KEY)
          setToken(null)
          setAdmin(null)
        }
      } finally {
        if (active) setLoading(false)
      }
    }

    void restoreSession()

    return () => {
      active = false
    }
  }, [token])

  const login = useCallback(
    async (email: string, password: string) => {
      const form = new URLSearchParams()
      form.set('username', email.trim().toLowerCase())
      form.set('password', password)

      const result = await apiRequest<LoginResponse>('/auth/login', {
        method: 'POST',
        body: form,
      })

      sessionStorage.setItem(TOKEN_KEY, result.access_token)
      setToken(result.access_token)

      try {
        await loadAdmin(result.access_token)
      } catch (error) {
        sessionStorage.removeItem(TOKEN_KEY)
        setToken(null)
        setAdmin(null)
        throw error
      }
    },
    [loadAdmin],
  )

  const value = useMemo(
    () => ({ admin, token, loading, login, logout }),
    [admin, token, loading, login, logout],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

// eslint-disable-next-line react-refresh/only-export-components
export function useAuth() {
  const context = useContext(AuthContext)

  if (!context) {
    throw new Error('useAuth must be used inside AuthProvider')
  }

  return context
}
