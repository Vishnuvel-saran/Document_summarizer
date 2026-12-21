import type { ReactNode } from 'react'

type AppLayoutProps = {
  email: string
  currentPath: string
  onNavigate: (path: string) => void
  onLogout: () => void
  children: ReactNode
}

function NavIcon({ name }: { name: 'dashboard' | 'documents' | 'settings' }) {
  const paths = {
    dashboard: (
      <>
        <rect x="3" y="3" width="7" height="7" rx="1.5" />
        <rect x="14" y="3" width="7" height="7" rx="1.5" />
        <rect x="14" y="14" width="7" height="7" rx="1.5" />
        <rect x="3" y="14" width="7" height="7" rx="1.5" />
      </>
    ),
    documents: (
      <>
        <path d="M7 3.75h7l4 4v12.5a1 1 0 0 1-1 1H7a2 2 0 0 1-2-2v-13a2.5 2.5 0 0 1 2-2.5Z" />
        <path d="M14 4v4h4M8.5 12h7M8.5 16h7" />
      </>
    ),
    settings: (
      <>
        <circle cx="12" cy="12" r="3" />
        <path d="m19.4 15 .1.1 1.1.9-1 1.8-1.4-.5a7.8 7.8 0 0 1-1.7 1l-.2 1.5h-2.1l-.3-1.5a7.8 7.8 0 0 1-1.7-1l-1.4.5-1-1.8 1.1-.9a7 7 0 0 1 0-2l-1.1-.9 1-1.8 1.4.5a7.8 7.8 0 0 1 1.7-1l.3-1.5h2.1l.2 1.5a7.8 7.8 0 0 1 1.7 1l1.4-.5 1 1.8-1.1.9a7 7 0 0 1-.1 2Z" />
      </>
    ),
  }
  return (
    <svg
      aria-hidden="true"
      className="nav-icon"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      {paths[name]}
    </svg>
  )
}

function AppLayout({
  email,
  currentPath,
  onNavigate,
  onLogout,
  children,
}: AppLayoutProps) {
  const documentSelected = currentPath.startsWith('/documents/')
  return (
    <div className="workspace-shell">
      <aside className="sidebar">
        <button className="brand-lockup sidebar-brand" onClick={() => onNavigate('/')}>
          <span className="brand-mark">D</span>
          <span>Document Intelligence</span>
        </button>
        <p className="sidebar-label">WORKSPACE</p>
        <nav className="sidebar-nav" aria-label="Main navigation">
          <button
            className={`nav-link ${currentPath === '/' ? 'active' : ''}`}
            onClick={() => onNavigate('/')}
          >
            <NavIcon name="dashboard" />
            Dashboard
          </button>
          <button
            className={`nav-link ${documentSelected || currentPath === '/documents' ? 'active' : ''}`}
            onClick={() => onNavigate('/documents')}
          >
            <NavIcon name="documents" />
            My Documents
          </button>
        </nav>
        <div className="sidebar-bottom">
          <p className="sidebar-label">PREFERENCES</p>
          <button
            className={`nav-link ${currentPath === '/settings' ? 'active' : ''}`}
            onClick={() => onNavigate('/settings')}
          >
            <NavIcon name="settings" />
            Settings
          </button>
          <div className="sidebar-account">
            <span className="account-avatar">{email.slice(0, 1).toUpperCase() || 'U'}</span>
            <span className="account-email" title={email}>{email}</span>
            <button type="button" className="logout-button" onClick={onLogout} aria-label="Sign out">
              ↗
            </button>
          </div>
        </div>
      </aside>
      <main className="workspace-main">
        <header className="workspace-topbar">
          <div className="breadcrumb">
            <span>Workspace</span>
            <span aria-hidden="true">/</span>
            <strong>
              {documentSelected
                ? 'Document'
                : currentPath === '/settings'
                  ? 'Settings'
                  : currentPath === '/documents'
                    ? 'My Documents'
                    : 'Dashboard'}
            </strong>
          </div>
          <div className="topbar-user">
            <span className="secure-dot" />
            Secure workspace
          </div>
        </header>
        <div className="workspace-content">{children}</div>
      </main>
    </div>
  )
}

export default AppLayout
