import { useState, type FormEvent } from 'react'
import logo from '../assets/logo.png'
import { Navigate, useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from '../auth/useAuth'

export default function LoginPage() {
  const { login, token, admin, loading } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()

  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)

  if (loading) {
    return (
      <div className="grid min-h-screen place-items-center bg-slate-50 text-sm text-slate-500">
        Loading your workspace...
      </div>
    )
  }

  if (token && admin) {
    return <Navigate to="/dashboard" replace />
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError('')
    setSubmitting(true)

    try {
      await login(email, password)
      const destination = location.state?.from?.pathname ?? '/dashboard'
      navigate(destination, { replace: true })
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to sign in')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <main className="login-shell">
      <section className="login-brand-panel">
        <div className="flex items-center gap-3">
          <img className="brand-logo" src={logo} alt="Bro Code logo" />
          <div>
            <strong className="block text-base font-bold tracking-tight">
              Bro Code
            </strong>
            <span className="mt-0.5 block text-[10px] text-slate-300">
              Business management platform
            </span>
          </div>
        </div>

        <div className="login-brand-content">
          <span className="inline-flex items-center gap-2 rounded-full border border-white/15 bg-white/5 px-3 py-2 text-[10px] font-semibold tracking-wide text-blue-100">
            <span className="size-1.5 rounded-full bg-teal-300" />
            ADMINISTRATION PORTAL
          </span>
          <h1>Your business. One powerful workspace.</h1>
          <p>
            Take control of your daily operations with one connected workspace.
            Manage orders, verify payments, organize your products, understand
            customer activity, and monitor business performance with confidence.
          </p>
        </div>

        <div className="login-brand-footer">
          © {new Date().getFullYear()} Bro Code. Authorized access only.
        </div>
      </section>

      <section className="login-form-panel">
        <div className="login-card">
          <div className="login-mobile-brand">
            <img className="brand-logo" src={logo} alt="Bro Code logo" />
            <div className="login-mobile-brand-text">
              <strong>Bro Code</strong>
              <small>Business management platform</small>
            </div>
          </div>
          <p className="mb-3 text-[10px] font-extrabold tracking-[0.16em] text-blue-600">
            ADMIN WORKSPACE
          </p>
          <h2>Welcome back</h2>
          <p className="login-card-description">
            Sign in with your administrator credentials to continue.
          </p>

          {location.state?.passwordChanged && (
            <div
              role="status"
              className="mb-5 rounded-lg border border-green-200 bg-green-50 p-3 text-xs leading-5 text-green-700"
            >
              Your password was changed successfully. Please sign in with your
              new password.
            </div>
          )}

          <form onSubmit={handleSubmit}>
            <label htmlFor="email" className="login-field-label">
              Email address
            </label>
            <input
              id="email"
              type="email"
              autoComplete="username"
              placeholder="admin@example.com"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              required
              className="login-input"
            />

            <label htmlFor="password" className="login-field-label">
              Password
            </label>
            <input
              id="password"
              type="password"
              autoComplete="current-password"
              placeholder="Enter your password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              required
              className="login-input"
            />

            {error && (
              <div
                role="alert"
                className="mt-4 rounded-lg border border-red-200 bg-red-50 p-3 text-xs leading-5 text-red-700"
              >
                {error}
              </div>
            )}

            <button
              type="submit"
              disabled={submitting}
              className="login-submit"
            >
              {submitting ? 'Signing in...' : 'Sign in to workspace'}
            </button>
          </form>

          <div className="mt-8 flex items-center justify-center gap-2 text-[10px] text-slate-400">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" className="size-4">
              <path strokeLinecap="round" strokeLinejoin="round" d="M12 22s8-4 8-11V5l-8-3-8 3v6c0 7 8 11 8 11z M9 12l2 2 4-4" />
            </svg>
            Secure sign-in · Authorized personnel only
          </div>
        </div>
      </section>
    </main>
  )
}
