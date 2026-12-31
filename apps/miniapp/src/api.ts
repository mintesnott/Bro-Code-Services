const API_BASE =
  import.meta.env.VITE_API_BASE_URL ?? 'http://127.0.0.1:8000/api/v1'

export interface ApiError extends Error {
  status?: number
  detail?: unknown
}

export async function request<T>(
  path: string,
  token?: string,
  options: RequestInit = {},
): Promise<T> {
  const headers = new Headers(options.headers)
  if (options.body) headers.set('Content-Type', 'application/json')
  if (token) headers.set('Authorization', `Bearer ${token}`)

  const response = await fetch(`${API_BASE}${path}`, { ...options, headers })
  if (!response.ok) {
    let message = `Request failed (${response.status})`
    let detail: unknown
    try {
      const body = await response.json() as { detail?: unknown }
      detail = body.detail
      if (typeof body.detail === 'string') message = body.detail
      else if (typeof body.detail === 'object' && body.detail !== null) {
        const item = body.detail as Record<string, unknown>
        if (typeof item.message === 'string') message = item.message
      }
    } catch {
      // Keep the HTTP status message if the response is not JSON.
    }
    const error = new Error(message) as ApiError
    error.status = response.status
    error.detail = detail
    throw error
  }

  if (response.status === 204) return undefined as T
  return response.json() as Promise<T>
}

export function post<T>(path: string, token: string, body?: unknown): Promise<T> {
  return request<T>(path, token, {
    method: 'POST',
    ...(body === undefined ? {} : { body: JSON.stringify(body) }),
  })
}

export function patch<T>(path: string, token: string, body: unknown): Promise<T> {
  return request<T>(path, token, { method: 'PATCH', body: JSON.stringify(body) })
}

export function put<T>(path: string, token: string, body: unknown): Promise<T> {
  return request<T>(path, token, { method: 'PUT', body: JSON.stringify(body) })
}

export function remove<T>(path: string, token: string): Promise<T> {
  return request<T>(path, token, { method: 'DELETE' })
}
