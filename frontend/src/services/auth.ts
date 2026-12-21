export type AuthSession = {
  accessToken: string
  refreshToken: string
  expiresAt: number
  email: string
}

const SESSION_KEY = 'document-intelligence-auth'

function getSupabaseConfig() {
  const url = import.meta.env.VITE_SUPABASE_URL?.replace(/\/$/, '')
  const anonKey = import.meta.env.VITE_SUPABASE_ANON_KEY
  if (!url || !anonKey) {
    throw new Error(
      'Authentication is not configured. Set VITE_SUPABASE_URL and VITE_SUPABASE_ANON_KEY in frontend/.env.',
    )
  }
  return { url, anonKey }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

async function responseError(response: Response) {
  let message = `Authentication request failed (${response.status}).`
  try {
    const body: unknown = await response.json()
    if (isRecord(body)) {
      const detail = body.msg ?? body.message ?? body.error_description
      if (typeof detail === 'string' && detail.trim()) message = detail
    }
  } catch {
    // Keep the HTTP status message when the provider doesn't return JSON.
  }
  return new Error(message)
}

function parseSession(value: unknown): AuthSession {
  if (!isRecord(value) || !isRecord(value.user)) {
    throw new Error('Authentication provider returned an invalid session.')
  }
  if (
    typeof value.access_token !== 'string' ||
    typeof value.refresh_token !== 'string' ||
    typeof value.expires_at !== 'number'
  ) {
    throw new Error('Authentication provider returned an incomplete session.')
  }
  return {
    accessToken: value.access_token,
    refreshToken: value.refresh_token,
    expiresAt: value.expires_at,
    email: typeof value.user.email === 'string' ? value.user.email : '',
  }
}

function saveSession(session: AuthSession) {
  window.sessionStorage.setItem(SESSION_KEY, JSON.stringify(session))
}

export function clearSavedSession() {
  window.sessionStorage.removeItem(SESSION_KEY)
}

function readSavedSession(): AuthSession | null {
  const stored = window.sessionStorage.getItem(SESSION_KEY)
  if (!stored) return null
  try {
    const value: unknown = JSON.parse(stored)
    if (!isRecord(value)) return null
    if (
      typeof value.accessToken !== 'string' ||
      typeof value.refreshToken !== 'string' ||
      typeof value.expiresAt !== 'number' ||
      typeof value.email !== 'string'
    ) {
      return null
    }
    return {
      accessToken: value.accessToken,
      refreshToken: value.refreshToken,
      expiresAt: value.expiresAt,
      email: value.email,
    }
  } catch {
    return null
  }
}

async function refreshSession(refreshToken: string): Promise<AuthSession> {
  const { url, anonKey } = getSupabaseConfig()
  const response = await fetch(`${url}/auth/v1/token?grant_type=refresh_token`, {
    method: 'POST',
    headers: {
      apikey: anonKey,
      'Content-Type': 'application/json',
      Accept: 'application/json',
    },
    body: JSON.stringify({ refresh_token: refreshToken }),
  })
  if (!response.ok) throw await responseError(response)
  const session = parseSession(await response.json())
  saveSession(session)
  return session
}

export async function restoreSession(): Promise<AuthSession | null> {
  const session = readSavedSession()
  if (!session) return null
  if (session.expiresAt > Math.floor(Date.now() / 1000) + 60) return session
  try {
    return await refreshSession(session.refreshToken)
  } catch (error) {
    clearSavedSession()
    throw error
  }
}

export async function signIn(email: string, password: string): Promise<AuthSession> {
  const { url, anonKey } = getSupabaseConfig()
  const response = await fetch(`${url}/auth/v1/token?grant_type=password`, {
    method: 'POST',
    headers: {
      apikey: anonKey,
      'Content-Type': 'application/json',
      Accept: 'application/json',
    },
    body: JSON.stringify({ email, password }),
  })
  if (!response.ok) throw await responseError(response)
  const session = parseSession(await response.json())
  saveSession(session)
  return session
}

export async function signOut(session: AuthSession): Promise<void> {
  const { url, anonKey } = getSupabaseConfig()
  try {
    const response = await fetch(`${url}/auth/v1/logout`, {
      method: 'POST',
      headers: {
        apikey: anonKey,
        Authorization: `Bearer ${session.accessToken}`,
        Accept: 'application/json',
      },
    })
    if (!response.ok) throw await responseError(response)
  } finally {
    clearSavedSession()
  }
}
