export type AdminRole = 'super_admin' | 'admin' | 'support'

export interface Admin {
  id: string
  email: string
  full_name: string
  role: AdminRole
  telegram_id: number | null
}

export interface LoginResponse {
  access_token: string
  token_type: string
}
