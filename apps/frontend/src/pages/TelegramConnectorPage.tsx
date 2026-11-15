import { useCallback, useEffect, useState } from 'react'
import { apiRequest } from '../api/client'
import { useAuth } from '../auth/useAuth'

interface LinkCodeResponse {
  code: string
  expires_in_seconds: number
}

interface CurrentAdmin {
  telegram_id: number | null
}

export default function TelegramConnectorPage() {
  const { token } = useAuth()
  const [telegramId, setTelegramId] = useState<number | null>(null)
  const [code, setCode] = useState<string | null>(null)
  const [expiresAt, setExpiresAt] = useState<number | null>(null)
  const [secondsLeft, setSecondsLeft] = useState(0)
  const [loading, setLoading] = useState(true)
  const [generating, setGenerating] = useState(false)
  const [error, setError] = useState('')
  const [copied, setCopied] = useState(false)

  const refreshStatus = useCallback(async (showLoading = true) => {
    if (!token) return
    if (showLoading) {
      setLoading(true)
      setError('')
    }

    try {
      const admin = await apiRequest<CurrentAdmin>('/auth/me', {}, token)
      setTelegramId(admin.telegram_id)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load Telegram status.')
    } finally {
      setLoading(false)
    }
  }, [token])

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void refreshStatus(false)
    }, 0)

    return () => window.clearTimeout(timer)
  }, [refreshStatus])

  useEffect(() => {
    if (!expiresAt) return

    const update = () => {
      const remaining = Math.max(0, Math.ceil((expiresAt - Date.now()) / 1000))
      setSecondsLeft(remaining)
      if (remaining === 0) setCode(null)
    }

    update()
    const timer = window.setInterval(update, 1000)
    return () => window.clearInterval(timer)
  }, [expiresAt])

  async function generateCode() {
    if (!token) return

    setGenerating(true)
    setError('')
    setCode(null)
    setCopied(false)

    try {
      const result = await apiRequest<LinkCodeResponse>(
        '/auth/telegram-link-code',
        { method: 'POST' },
        token,
      )
      setCode(result.code)
      setExpiresAt(Date.now() + result.expires_in_seconds * 1000)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not generate a linking code.')
    } finally {
      setGenerating(false)
    }
  }

  async function copyCode() {
    if (!code) return
    try {
      await navigator.clipboard.writeText(`/link ${code}`)
      setCopied(true)
    } catch {
      setError('Could not copy automatically. Select and copy the command manually.')
    }
  }

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <div>
        <p className="text-xs font-bold uppercase tracking-widest text-slate-400">
          Account connection
        </p>
        <h2 className="mt-2 text-2xl font-bold text-brand-dark">Telegram connector</h2>
        <p className="mt-2 text-sm leading-6 text-slate-600">
          Link your personal Telegram account to your Bro Code 5G dashboard account.
          This allows the bot to identify you when you manage assigned orders.
        </p>
      </div>

      <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h3 className="font-semibold text-brand-dark">Connection status</h3>
          <button
            type="button"
            onClick={() => void refreshStatus()}
            disabled={loading}
            className="rounded-lg border border-slate-300 px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
          >
            {loading ? 'Checking…' : 'Refresh status'}
          </button>
        </div>

        {loading ? (
          <p className="mt-4 text-sm text-slate-500">Checking your Telegram connection…</p>
        ) : telegramId !== null ? (
          <div className="mt-4 rounded-xl border border-green-200 bg-green-50 p-4">
            <p className="font-semibold text-green-800">✓ Telegram account linked</p>
            <p className="mt-1 text-sm text-green-700">
              Your linked Telegram ID: <strong>{telegramId}</strong>
            </p>
          </div>
        ) : (
          <div className="mt-4 rounded-xl border border-amber-200 bg-amber-50 p-4">
            <p className="font-semibold text-amber-800">Telegram account not linked</p>
            <p className="mt-1 text-sm text-amber-700">
              Generate a code below and send it to the Bro Code 5G bot.
            </p>
          </div>
        )}
      </section>

      {telegramId === null && !loading && (
        <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          <h3 className="font-semibold text-brand-dark">Connect your Telegram account</h3>
          <ol className="mt-4 list-decimal space-y-3 pl-5 text-sm leading-6 text-slate-600">
            <li>Make sure your Telegram account is authorized by the bot administrator.</li>
            <li>Generate a one-time linking code below.</li>
            <li>Open a private chat with the Bro Code 5G bot.</li>
            <li>Send the command shown below before the code expires.</li>
            <li>Return here and refresh the connection status.</li>
          </ol>

          <button
            type="button"
            onClick={() => void generateCode()}
            disabled={generating}
            className="mt-6 rounded-lg bg-brand px-5 py-3 text-sm font-semibold text-white hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {generating ? 'Generating…' : code ? 'Generate a new code' : 'Generate linking code'}
          </button>

          {code && (
            <div className="mt-5 rounded-xl border border-blue-200 bg-blue-50 p-4">
              <p className="text-xs font-bold uppercase tracking-wide text-blue-800">
                Your one-time Telegram command
              </p>
              <code className="mt-3 block break-all rounded-lg bg-white p-4 text-base font-bold text-blue-950">
                /link {code}
              </code>
              <div className="mt-3 flex flex-wrap items-center gap-3">
                <button
                  type="button"
                  onClick={() => void copyCode()}
                  className="rounded-lg bg-blue-900 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800"
                >
                  {copied ? 'Copied' : 'Copy command'}
                </button>
                <span className="text-sm text-blue-800">
                  Expires in {Math.floor(secondsLeft / 60)}:
                  {String(secondsLeft % 60).padStart(2, '0')}
                </span>
              </div>
              <p className="mt-3 text-xs leading-5 text-blue-800">
                This code can be used once and expires after 10 minutes. Generating
                another code invalidates the previous unused code.
              </p>
            </div>
          )}
        </section>
      )}

      {error && (
        <div role="alert" className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-700">
          {error}
        </div>
      )}
    </div>
  )
}
