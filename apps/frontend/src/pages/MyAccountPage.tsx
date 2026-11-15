import { useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { apiRequest } from '../api/client'
import { useAuth } from '../auth/useAuth'

export default function MyAccountPage() {
  const { admin, token, logout } = useAuth()
  const navigate = useNavigate()

  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError('')

    if (newPassword.length < 10) {
      setError('Your new password must contain at least 10 characters.')
      return
    }

    if (newPassword !== confirmPassword) {
      setError('The new passwords do not match.')
      return
    }

    if (currentPassword === newPassword) {
      setError('Your new password must be different from your current password.')
      return
    }

    if (!token) {
      setError('Your session has expired. Please sign in again.')
      return
    }

    setSubmitting(true)

    try {
      await apiRequest<void>(
        '/auth/change-password',
        {
          method: 'POST',
          body: JSON.stringify({
            current_password: currentPassword,
            new_password: newPassword,
          }),
        },
        token,
      )

      logout()
      navigate('/login', {
        replace: true,
        state: { passwordChanged: true },
      })
    } catch (err) {
      setError(
        err instanceof Error ? err.message : 'Unable to change your password.',
      )
    } finally {
      setSubmitting(false)
    }
  }

  if (!admin) return null

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <div>
        <h2 className="text-2xl font-bold text-brand-dark">My Account</h2>
        <p className="mt-2 text-sm text-slate-500">
          Manage your account information and security.
        </p>
      </div>

      <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <h3 className="text-lg font-bold text-brand-dark">Account information</h3>

        <div className="mt-5 grid gap-4 sm:grid-cols-2">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wide text-slate-400">
              Full name
            </p>
            <p className="mt-1 text-sm font-medium text-slate-800">
              {admin.full_name}
            </p>
          </div>

          <div>
            <p className="text-xs font-semibold uppercase tracking-wide text-slate-400">
              Email address
            </p>
            <p className="mt-1 text-sm font-medium text-slate-800">
              {admin.email}
            </p>
          </div>

          <div>
            <p className="text-xs font-semibold uppercase tracking-wide text-slate-400">
              Role
            </p>
            <p className="mt-1 text-sm font-medium capitalize text-slate-800">
              {admin.role.replace('_', ' ')}
            </p>
          </div>
        </div>
      </section>

      <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <div>
          <h3 className="text-lg font-bold text-brand-dark">Change password</h3>
          <p className="mt-1 text-sm text-slate-500">
            Choose a new password with at least 10 characters.
          </p>
        </div>

        <form onSubmit={handleSubmit} className="mt-6 grid max-w-xl gap-4">
          <div>
            <label
              htmlFor="current-password"
              className="mb-1.5 block text-sm font-semibold text-slate-700"
            >
              Current password
            </label>
            <input
              id="current-password"
              type="password"
              autoComplete="current-password"
              value={currentPassword}
              onChange={(event) => setCurrentPassword(event.target.value)}
              required
              className="w-full rounded-lg border border-slate-300 px-3.5 py-3 text-sm outline-none focus:border-blue-500 focus:ring-4 focus:ring-blue-500/10"
            />
          </div>

          <div>
            <label
              htmlFor="new-password"
              className="mb-1.5 block text-sm font-semibold text-slate-700"
            >
              New password
            </label>
            <input
              id="new-password"
              type="password"
              autoComplete="new-password"
              minLength={10}
              maxLength={128}
              value={newPassword}
              onChange={(event) => setNewPassword(event.target.value)}
              required
              className="w-full rounded-lg border border-slate-300 px-3.5 py-3 text-sm outline-none focus:border-blue-500 focus:ring-4 focus:ring-blue-500/10"
            />
          </div>

          <div>
            <label
              htmlFor="confirm-password"
              className="mb-1.5 block text-sm font-semibold text-slate-700"
            >
              Confirm new password
            </label>
            <input
              id="confirm-password"
              type="password"
              autoComplete="new-password"
              minLength={10}
              maxLength={128}
              value={confirmPassword}
              onChange={(event) => setConfirmPassword(event.target.value)}
              required
              className="w-full rounded-lg border border-slate-300 px-3.5 py-3 text-sm outline-none focus:border-blue-500 focus:ring-4 focus:ring-blue-500/10"
            />
          </div>

          {error && (
            <div
              role="alert"
              className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700"
            >
              {error}
            </div>
          )}

          <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-800">
            After changing your password, you will be logged out. Sign in again
            using your new password.
          </div>

          <button
            type="submit"
            disabled={submitting}
            className="mt-2 rounded-lg bg-brand px-5 py-3 text-sm font-bold text-white transition hover:bg-blue-900 disabled:cursor-wait disabled:opacity-60 sm:w-fit"
          >
            {submitting ? 'Changing password...' : 'Change password'}
          </button>
        </form>
      </section>
    </div>
  )
}
