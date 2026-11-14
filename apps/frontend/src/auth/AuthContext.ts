import { createContext } from 'react'
import type { Admin } from '../types/auth'

export interface AuthContextValue {
  admin: Admin | null
  token: string | null
  loading: boolean
  login: (email: string, password: string) => Promise<void>
  logout: () => void
}

export const AuthContext = createContext<AuthContextValue | null>(null)
