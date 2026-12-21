import { useState, type FormEvent } from 'react'

type LoginPageProps = {
  onLogin: (email: string, password: string) => Promise<void>
  initialMessage: string | null
}

function LoginPage({ onLogin, initialMessage }: LoginPageProps) {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(initialMessage)
  const [isSubmitting, setIsSubmitting] = useState(false)
  const isConfigured =
    Boolean(import.meta.env.VITE_SUPABASE_URL) &&
    Boolean(import.meta.env.VITE_SUPABASE_ANON_KEY)

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError(null)
    setIsSubmitting(true)
    try {
      await onLogin(email.trim(), password)
    } catch (loginError) {
      setError(
        loginError instanceof Error ? loginError.message : 'Sign in failed. Try again.',
      )
    } finally {
      setIsSubmitting(false)
    }
  }

  return (
    <main className="login-page">
      <section className="login-story">
        <div className="brand-lockup">
          <span className="brand-mark">D</span>
          <span>Document Intelligence</span>
        </div>
        <div className="login-story-copy">
          <p className="eyebrow">YOUR PRIVATE DOCUMENT WORKSPACE</p>
          <h1>Find the details that matter.</h1>
          <p>
            Turn long documents into clear summaries, important clauses, and
            answers you can trace back to the source.
          </p>
        </div>
        <div className="login-proof">
          <span className="proof-icon">✓</span>
          <span>Evidence-backed insights. Your documents stay yours.</span>
        </div>
      </section>

      <section className="login-panel">
        <div className="login-form-wrap">
          <p className="eyebrow">WELCOME BACK</p>
          <h2>Sign in to your workspace</h2>
          <p className="login-description">
            Use your account credentials to continue.
          </p>
          {!isConfigured && (
            <div className="inline-alert" role="alert">
              Set <code>VITE_SUPABASE_URL</code> and{' '}
              <code>VITE_SUPABASE_ANON_KEY</code> in <code>frontend/.env</code>{' '}
              to enable sign in.
            </div>
          )}
          {error && (
            <div className="inline-alert" role="alert">
              {error}
            </div>
          )}
          <form onSubmit={(event) => void handleSubmit(event)} className="login-form">
            <label htmlFor="email">Email address</label>
            <input
              id="email"
              name="email"
              type="email"
              autoComplete="email"
              placeholder="you@company.com"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              required
            />
            <div className="password-label">
              <label htmlFor="password">Password</label>
            </div>
            <input
              id="password"
              name="password"
              type="password"
              autoComplete="current-password"
              placeholder="Enter your password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              required
            />
            <button
              className="button button-primary login-submit"
              type="submit"
              disabled={!isConfigured || isSubmitting}
            >
              {isSubmitting ? 'Signing in…' : 'Sign in'}
              {!isSubmitting && <span aria-hidden="true">→</span>}
            </button>
          </form>
          <p className="login-footnote">
            Authentication is securely handled by your Supabase project.
          </p>
        </div>
      </section>
    </main>
  )
}

export default LoginPage
