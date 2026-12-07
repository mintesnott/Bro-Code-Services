const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL ?? 'http://127.0.0.1:8000/api/v1'

function formatErrorDetail(detail: unknown): string {
  if (typeof detail === 'string') return detail

  if (Array.isArray(detail)) {
    return detail.map((item) => {
      if (typeof item !== 'object' || item === null) return String(item)

      const entry = item as Record<string, unknown>
      const location = Array.isArray(entry.loc)
        ? entry.loc.join('.')
        : ''
      const rawMessage = typeof entry.msg === 'string'
        ? entry.msg
        : typeof entry.message === 'string'
          ? entry.message
          : ''
      const message = rawMessage === 'String should have at least 3 characters'
        && location.endsWith('currency')
          ? 'Currency shall be at least 3 letters.'
          : rawMessage

      if (
        location.endsWith('currency')
        && message === 'Currency shall be at least 3 letters.'
      ) {
        return message
      }

      return location && message
        ? `${location}: ${message}`
        : message || JSON.stringify(item)
    }).join('; ')
  }

  if (typeof detail === 'object' && detail !== null) {
    const entry = detail as Record<string, unknown>

    for (const key of ['message', 'msg', 'error']) {
      if (typeof entry[key] === 'string') return entry[key] as string
    }

    return JSON.stringify(detail)
  }

  return String(detail)
}

export async function apiRequest<T>(
  path: string,
  options: RequestInit = {},
  token?: string,
): Promise<T> {
  const headers = new Headers(options.headers)

  if (options.body && !(options.body instanceof URLSearchParams)) {
    headers.set('Content-Type', 'application/json')
  }

  if (token) {
    headers.set('Authorization', `Bearer ${token}`)
  }

  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers,
  })

  if (!response.ok) {
    let message = `Request failed (${response.status})`

    try {
      const data: unknown = await response.json()
      if (typeof data === 'object' && data !== null && 'detail' in data) {
        message = formatErrorDetail(data.detail) || message
      }
    } catch {
      // Keep the default error message when the response is not JSON.
    }

    throw new Error(message)
  }

  if (response.status === 204) {
    return undefined as T
  }

  return response.json() as Promise<T>
}
