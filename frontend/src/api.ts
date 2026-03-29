// In-memory token storage (NOT localStorage for security)
let accessToken: string | null = null
let refreshTokenValue: string | null = null

export function getToken(): string | null {
  return accessToken
}

export function isAuthenticated(): boolean {
  return accessToken !== null
}

export function clearTokens(): void {
  accessToken = null
  refreshTokenValue = null
}

export async function login(
  username: string,
  password: string,
): Promise<{ access_token: string; refresh_token: string; token_type: string; expires_in: number }> {
  const res = await fetch('/api/auth/login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username, password }),
  })
  if (!res.ok) {
    const body = await res.json().catch(() => ({ detail: 'Login failed' }))
    throw new Error(body.detail || 'Login failed')
  }
  const data = await res.json()
  accessToken = data.access_token
  refreshTokenValue = data.refresh_token
  return data
}

export async function refreshToken(): Promise<void> {
  if (!refreshTokenValue) throw new Error('No refresh token')
  const res = await fetch('/api/auth/refresh', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ refresh_token: refreshTokenValue }),
  })
  if (!res.ok) {
    clearTokens()
    throw new Error('Token refresh failed')
  }
  const data = await res.json()
  accessToken = data.access_token
  refreshTokenValue = data.refresh_token
}

export function logout(): void {
  clearTokens()
}

export async function apiFetch(url: string, options: RequestInit = {}): Promise<Response> {
  const headers = new Headers(options.headers)
  if (accessToken) {
    headers.set('Authorization', `Bearer ${accessToken}`)
  }
  return fetch(url, { ...options, headers })
}
