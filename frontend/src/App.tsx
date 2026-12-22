import { useCallback, useEffect, useState } from 'react'
import './App.css'
import AppLayout from './components/AppLayout'
import LoginPage from './components/LoginPage'
import Dashboard from './pages/Dashboard'
import DocumentWorkspace from './pages/DocumentWorkspace'
import {
  clearSavedSession,
  restoreSession,
  signIn,
  signOut,
  type AuthSession,
} from './services/auth'

function App() {
  const [session, setSession] = useState<AuthSession | null>(null)
  const [isRestoring, setIsRestoring] = useState(true)
  const [authMessage, setAuthMessage] = useState<string | null>(null)
  const [path, setPath] = useState(window.location.pathname)

  useEffect(() => {
    let active = true
    void restoreSession()
      .then((savedSession) => {
        if (active) setSession(savedSession)
      })
      .catch((error: unknown) => {
        if (active) {
          setAuthMessage(
            error instanceof Error ? error.message : 'Could not restore your session.',
          )
        }
      })
      .finally(() => {
        if (active) setIsRestoring(false)
      })
    return () => {
      active = false
    }
  }, [])

  useEffect(() => {
    const handlePopState = () => setPath(window.location.pathname)
    window.addEventListener('popstate', handlePopState)
    return () => window.removeEventListener('popstate', handlePopState)
  }, [])

  const navigate = useCallback((destination: string) => {
    window.history.pushState(null, '', destination)
    setPath(window.location.pathname)
  }, [])

  const handleLogin = useCallback(async (email: string, password: string) => {
    const authenticatedSession = await signIn(email, password)
    setSession(authenticatedSession)
    setAuthMessage(null)
    navigate('/')
  }, [navigate])

  const handleLogout = useCallback(async () => {
    if (!session) return
    try {
      await signOut(session)
    } catch (error) {
      setAuthMessage(
        error instanceof Error ? error.message : 'Could not complete sign out.',
      )
    } finally {
      setSession(null)
      navigate('/')
    }
  }, [navigate, session])

  const handleUnauthorized = useCallback(() => {
    clearSavedSession()
    setSession(null)
    setAuthMessage('Your session expired. Sign in again to continue.')
    navigate('/')
  }, [navigate])

  if (isRestoring) {
    return (
      <main className="session-loading" aria-live="polite">
        <span className="brand-mark">D</span>
        <p>Restoring your secure workspace...</p>
      </main>
    )
  }

  if (!session) {
    return <LoginPage onLogin={handleLogin} initialMessage={authMessage} />
  }

  const documentRoute = path.match(/^\/documents\/([^/]+)\/?$/)
  const isSettingsRoute = path === '/settings'
  const content = isSettingsRoute ? (
    <section className="settings-page">
      <p className="eyebrow">PREFERENCES</p>
      <h1>Settings</h1>
      <p>Workspace and connection settings are managed by your administrator.</p>
      <div className="settings-account">
        <span className="settings-avatar">{session.email.slice(0, 1).toUpperCase() || 'U'}</span>
        <div>
          <strong>Signed in</strong>
          <span>{session.email}</span>
        </div>
      </div>
    </section>
  ) : documentRoute ? (
    <DocumentWorkspace
      key={documentRoute[1]}
      accessToken={session.accessToken}
      documentId={decodeURIComponent(documentRoute[1])}
      onUnauthorized={handleUnauthorized}
      onBack={() => navigate('/')}
    />
  ) : (
    <Dashboard
      accessToken={session.accessToken}
      onUnauthorized={handleUnauthorized}
      onOpenDocument={(documentId) => navigate(`/documents/${encodeURIComponent(documentId)}`)}
      view={path === '/documents' ? 'documents' : 'dashboard'}
      onNavigateToDashboard={() => navigate('/')}
    />
  )

  return (
    <AppLayout
      email={session.email}
      currentPath={path}
      onNavigate={navigate}
      onLogout={() => void handleLogout()}
    >
      {content}
      {authMessage && (
        <div className="global-notice" role="status">
          {authMessage}
          <button type="button" onClick={() => setAuthMessage(null)} aria-label="Dismiss message">
            ×
          </button>
        </div>
      )}
    </AppLayout>
  )
}

export default App
