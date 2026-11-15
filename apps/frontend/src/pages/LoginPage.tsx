import { useState, type FormEvent } from 'react'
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
    return <div className="grid min-h-screen place-items-center text-slate-500">Loading...</div>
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
    <main className="grid min-h-screen place-items-center bg-[radial-gradient(circle_at_15%_15%,#dceafe_0,transparent_32%),radial-gradient(circle_at_85%_85%,#d9f2eb_0,transparent_30%),#f5f7fb] p-6">
      <section className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-8 shadow-2xl shadow-slate-900/10 sm:p-10">
        <div className="grid size-12 place-items-center rounded-xl bg-brand text-lg font-extrabold tracking-tight text-white">
          BC
        </div>

        <p className="mb-2 mt-6 text-xs font-extrabold tracking-[0.15em] text-slate-500">
          BRO CODE 5G
        </p>
        <h1 className="text-3xl font-bold tracking-tight text-brand-dark">
          Welcome back
        </h1>
        <p className="mb-8 mt-2 text-sm leading-6 text-slate-500">
          Sign in to access your administration workspace.
        </p>
        {location.state?.passwordChanged && (
          <div
            role="status"
            className="mb-5 rounded-lg border border-green-200 bg-green-50 p-3 text-sm text-green-700"
          >
            Your password was changed successfully. Please sign in with your new password.
          </div>
        )}

        <form onSubmit={handleSubmit} className="grid gap-3">
          <label htmlFor="email" className="mt-2 text-sm font-semibold text-slate-700">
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
            className="w-full rounded-lg border border-slate-300 px-3.5 py-3 text-sm text-slate-800 outline-none transition focus:border-blue-500 focus:ring-4 focus:ring-blue-500/10"
          />

          <label htmlFor="password" className="mt-2 text-sm font-semibold text-slate-700">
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
            className="w-full rounded-lg border border-slate-300 px-3.5 py-3 text-sm text-slate-800 outline-none transition focus:border-blue-500 focus:ring-4 focus:ring-blue-500/10"
          />

          {error && (
            <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={submitting}
            className="mt-4 rounded-lg bg-brand px-4 py-3.5 text-sm font-bold text-white transition hover:bg-blue-900 disabled:cursor-wait disabled:opacity-60"
          >
            {submitting ? 'Signing in...' : 'Sign in'}
          </button>
        </form>

        <p className="mt-7 text-center text-xs text-slate-400">
          Authorized personnel only
        </p>
      </section>
    </main>
  )
}
