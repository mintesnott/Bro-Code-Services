import { useEffect, useMemo, useState } from 'react'
import { apiRequest } from '../api/client'
import { useAuth } from '../auth/useAuth'

type PaymentStatus = 'pending' | 'needs_review' | 'verified' | 'rejected'
type PaymentMethod = 'telebirr' | 'cbe_birr' | 'bank_transfer'
type TransactionStatus = 'unmatched' | 'review' | 'matched' | 'ignored'

interface Customer {
  id: string
  telegram_id: number | null
  full_name: string
  telegram_username: string | null
  phone: string | null
  is_blocked: boolean
}

interface Payment {
  id: string
  order_id: string
  order_number: string
  customer: Customer
  method: PaymentMethod
  status: PaymentStatus
  amount: string
  currency: string
  receiving_account_id: string | null
  claimed_reference: string | null
  payer_name: string | null
  payer_phone: string | null
  payer_account: string | null
  proof_url: string | null
  verification_method: string | null
  review_reason: string | null
  admin_note: string | null
  reviewed_by: string | null
  reviewed_at: string | null
  verified_at: string | null
  created_at: string
}

interface BankTransaction {
  id: string
  device_id: string
  receiving_account_id: string | null
  method: PaymentMethod
  reference: string
  amount: string
  currency: string
  sender_name: string | null
  sender_phone: string | null
  sender_account_hint: string | null
  received_at: string
  occurred_at: string | null
  raw_message: string
  status: TransactionStatus
  payment_id: string | null
  matched_at: string | null
  admin_note: string | null
  created_at: string
}

interface DeviceMessage {
  id: string
  device_id: string
  sender: string | null
  body: string | null
  received_at: string
  status: string
  provider: string | null
  detail: string | null
  bank_transaction_id: string | null
  reviewed_by: string | null
  reviewed_at: string | null
  created_at: string
}

const paymentStatuses: PaymentStatus[] = [
  'pending',
  'needs_review',
  'verified',
  'rejected',
]

const paymentMethods: PaymentMethod[] = [
  'telebirr',
  'cbe_birr',
  'bank_transfer',
]

const statusStyles: Record<PaymentStatus, string> = {
  pending: 'bg-amber-50 text-amber-700 ring-amber-200',
  needs_review: 'bg-orange-50 text-orange-700 ring-orange-200',
  verified: 'bg-emerald-50 text-emerald-700 ring-emerald-200',
  rejected: 'bg-red-50 text-red-700 ring-red-200',
}

function label(value: string) {
  return value.replaceAll('_', ' ').replace(/\b\w/g, (letter) => letter.toUpperCase())
}

function money(amount: string, currency: string) {
  return `${new Intl.NumberFormat('en', { maximumFractionDigits: 2 }).format(Number(amount))} ${currency}`
}

function dateTime(value: string) {
  return new Intl.DateTimeFormat('en', {
    dateStyle: 'medium',
    timeStyle: 'short',
    timeZone: 'Africa/Addis_Ababa',
  }).format(new Date(value))
}

function StatusBadge({ status }: { status: PaymentStatus }) {
  return (
    <span className={`inline-flex whitespace-nowrap rounded-full px-2.5 py-1 text-[11px] font-semibold ring-1 ring-inset ${statusStyles[status]}`}>
      {label(status)}
    </span>
  )
}

function Section({
  title,
  children,
}: {
  title: string
  children: React.ReactNode
}) {
  return (
    <section className="rounded-xl border border-slate-200 bg-white p-4">
      <h3 className="mb-3 text-sm font-bold text-brand-dark">{title}</h3>
      {children}
    </section>
  )
}

function EmptyState({ message }: { message: string }) {
  return (
    <div className="rounded-xl border border-dashed border-slate-300 bg-slate-50 px-6 py-12 text-center text-sm text-slate-500">
      {message}
    </div>
  )
}

export default function PaymentsPage() {
  const { token, admin } = useAuth()
  const isSuperAdmin = admin?.role === 'super_admin'

  const [payments, setPayments] = useState<Payment[]>([])
  const [transactions, setTransactions] = useState<BankTransaction[]>([])
  const [deviceMessages, setDeviceMessages] = useState<DeviceMessage[]>([])
  const [activeTab, setActiveTab] = useState<'payments' | 'transactions' | 'sms-review'>('payments')

  const [status, setStatus] = useState<'all' | PaymentStatus>('all')
  const [method, setMethod] = useState<'all' | PaymentMethod>('all')
  const [search, setSearch] = useState('')

  const [loading, setLoading] = useState(true)
  const [transactionsLoading, setTransactionsLoading] = useState(false)
  const [deviceMessagesLoading, setDeviceMessagesLoading] = useState(false)
  const [error, setError] = useState('')
  const [transactionError, setTransactionError] = useState('')
  const [deviceMessagesError, setDeviceMessagesError] = useState('')
  const [reloadKey, setReloadKey] = useState(0)

  const [selected, setSelected] = useState<Payment | null>(null)
  const [selectedTransactionId, setSelectedTransactionId] = useState('')
  const [actionNote, setActionNote] = useState('')
  const [rejectReason, setRejectReason] = useState('')
  const [ignoreReason, setIgnoreReason] = useState('')
  const [ignoreTarget, setIgnoreTarget] = useState<BankTransaction | null>(null)
  const [actionError, setActionError] = useState('')
  const [actionLoading, setActionLoading] = useState(false)

  useEffect(() => {
    let active = true

    async function loadPayments() {
      if (!token) return

      try {
        const result = await apiRequest<Payment[]>(
          '/admin/payments?limit=200',
          {},
          token,
        )

        if (active) setPayments(result)
      } catch (err) {
        if (active) {
          setError(err instanceof Error ? err.message : 'Unable to load payments.')
        }
      } finally {
        if (active) setLoading(false)
      }
    }

    void loadPayments()

    return () => {
      active = false
    }
  }, [token, reloadKey])

  useEffect(() => {
    if (!token || !isSuperAdmin) return

    const accessToken = token
    let active = true

    async function loadTransactions() {
      try {
        const [unmatched, review] = await Promise.all([
          apiRequest<BankTransaction[]>('/admin/bank-transactions?status=unmatched&limit=200', {}, accessToken),
          apiRequest<BankTransaction[]>('/admin/bank-transactions?status=review&limit=200', {}, accessToken),
        ])

        const uniqueTransactions = new Map<string, BankTransaction>()
        for (const transaction of [...unmatched, ...review]) {
          uniqueTransactions.set(transaction.id, transaction)
        }

        const result = [...uniqueTransactions.values()].sort(
          (a, b) => new Date(b.received_at).getTime() - new Date(a.received_at).getTime(),
        )

        if (active) setTransactions(result)
      } catch (err) {
        if (active) {
          setTransactionError(
            err instanceof Error ? err.message : 'Unable to load bank transactions.',
          )
        }
      } finally {
        if (active) setTransactionsLoading(false)
      }
    }

    void loadTransactions()

    return () => {
      active = false
    }
  }, [token, isSuperAdmin, reloadKey])

  useEffect(() => {
    if (!token || !isSuperAdmin) return

    const accessToken = token
    let active = true

    async function loadDeviceMessages() {
      setDeviceMessagesLoading(true)
      setDeviceMessagesError('')

      try {
        const result = await apiRequest<DeviceMessage[]>(
          '/admin/device-messages?status=outgoing_review&pending_only=true&limit=200',
          {},
          accessToken,
        )
        if (active) setDeviceMessages(result)
      } catch (err) {
        if (active) {
          setDeviceMessagesError(
            err instanceof Error ? err.message : 'Unable to load SMS review messages.',
          )
        }
      } finally {
        if (active) setDeviceMessagesLoading(false)
      }
    }

    void loadDeviceMessages()

    return () => {
      active = false
    }
  }, [token, isSuperAdmin, reloadKey])

  const filteredPayments = useMemo(() => {
    const query = search.trim().toLowerCase()

    return payments.filter((payment) => {
      if (status !== 'all' && payment.status !== status) return false
      if (method !== 'all' && payment.method !== method) return false
      if (!query) return true

      const searchable = [
        payment.order_number,
        payment.customer.full_name,
        payment.customer.telegram_username,
        payment.customer.phone,
        payment.claimed_reference,
        payment.payer_name,
        payment.payer_phone,
        payment.payer_account,
      ].filter(Boolean).join(' ').toLowerCase()

      return searchable.includes(query)
    })
  }, [payments, status, method, search])

  const counts = useMemo(() => ({
    total: payments.length,
    pending: payments.filter((item) => item.status === 'pending').length,
    review: payments.filter((item) => item.status === 'needs_review').length,
    verified: payments.filter((item) => item.status === 'verified').length,
    rejected: payments.filter((item) => item.status === 'rejected').length,
  }), [payments])

  function openPayment(payment: Payment) {
    setSelected(payment)
    setSelectedTransactionId('')
    setActionNote('')
    setRejectReason('')
    setActionError('')
  }

  function closePayment() {
    if (actionLoading) return
    setSelected(null)
    setActionError('')
    setSelectedTransactionId('')
    setActionNote('')
    setRejectReason('')
  }

  async function runAction(
    path: string,
    body?: Record<string, string>,
  ) {
    if (!token || actionLoading) return false

    setActionLoading(true)
    setActionError('')

    try {
      await apiRequest<unknown>(
        path,
        {
          method: 'POST',
          ...(body ? { body: JSON.stringify(body) } : {}),
        },
        token,
      )

      setSelected(null)
      setIgnoreTarget(null)
      setSelectedTransactionId('')
      setActionNote('')
      setRejectReason('')
      setIgnoreReason('')
      setReloadKey((value) => value + 1)
      return true
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'The action failed.')
      return false
    } finally {
      setActionLoading(false)
    }
  }

  async function markDeviceMessageReviewed(messageId: string) {
    if (!token || actionLoading) return

    setActionLoading(true)
    setDeviceMessagesError('')

    try {
      await apiRequest<unknown>(
        `/admin/device-messages/${messageId}/review`,
        { method: 'POST' },
        token,
      )
      setReloadKey((value) => value + 1)
    } catch (err) {
      setDeviceMessagesError(
        err instanceof Error ? err.message : 'Unable to mark this SMS as reviewed.',
      )
    } finally {
      setActionLoading(false)
    }
  }

  async function approvePayment() {
    if (!selected) return

    if (!selectedTransactionId && !actionNote.trim()) {
      setActionError('A note is required when approving without bank evidence.')
      return
    }

    const body: Record<string, string> = {}
    if (selectedTransactionId) {
      body.bank_transaction_id = selectedTransactionId
    }
    if (actionNote.trim()) {
      body.note = actionNote.trim()
    }

    await runAction(`/admin/payments/${selected.id}/approve`, body)
  }

  async function rejectPayment() {
    if (!selected) return

    if (rejectReason.trim().length < 3) {
      setActionError('Please provide a rejection reason of at least 3 characters.')
      return
    }

    await runAction(`/admin/payments/${selected.id}/reject`, {
      reason: rejectReason.trim(),
    })
  }

  async function rematchPayment() {
    if (!selected) return
    await runAction(`/admin/payments/${selected.id}/rematch`)
  }

  async function ignoreTransaction() {
    if (!ignoreTarget) return

    if (ignoreReason.trim().length < 3) {
      setActionError('Please provide a reason of at least 3 characters.')
      return
    }

    await runAction(
      `/admin/bank-transactions/${ignoreTarget.id}/ignore`,
      { reason: ignoreReason.trim() },
    )
  }

  const canReview = selected
    && (selected.status === 'pending' || selected.status === 'needs_review')

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-bold text-brand-dark">Payments</h1>
          <p className="mt-1 text-sm text-slate-500">
            Review customer payment claims and bank transaction evidence.
          </p>
        </div>
        <button
          type="button"
          onClick={() => setReloadKey((value) => value + 1)}
          className="rounded-lg border border-slate-200 bg-white px-4 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50"
        >
          Refresh data
        </button>
      </div>

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
        {[
          { title: 'Loaded claims', value: counts.total },
          { title: 'Pending', value: counts.pending },
          { title: 'Needs review', value: counts.review },
          { title: 'Verified', value: counts.verified },
          { title: 'Rejected', value: counts.rejected },
        ].map((item) => (
          <div key={item.title} className="rounded-xl border border-slate-200 bg-white p-4">
            <p className="text-xs font-medium text-slate-500">{item.title}</p>
            <p className="mt-2 text-2xl font-bold text-brand-dark">{item.value}</p>
          </div>
        ))}
      </div>

      {isSuperAdmin && (
        <div className="flex gap-2 border-b border-slate-200">
          <button
            type="button"
            onClick={() => setActiveTab('payments')}
            className={`border-b-2 px-4 py-3 text-sm font-semibold ${activeTab === 'payments' ? 'border-brand text-brand-dark' : 'border-transparent text-slate-500 hover:text-slate-800'}`}
          >
            Payment claims
          </button>
          <button
            type="button"
            onClick={() => setActiveTab('transactions')}
            className={`border-b-2 px-4 py-3 text-sm font-semibold ${activeTab === 'transactions' ? 'border-brand text-brand-dark' : 'border-transparent text-slate-500 hover:text-slate-800'}`}
          >
            Unmatched transactions
            {transactions.length > 0 && (
              <span className="ml-2 rounded-full bg-amber-100 px-2 py-0.5 text-[10px] text-amber-800">
                {transactions.length}
              </span>
            )}
          </button>
          <button
            type="button"
            onClick={() => setActiveTab('sms-review')}
            className={`border-b-2 px-4 py-3 text-sm font-semibold ${activeTab === 'sms-review' ? 'border-brand text-brand-dark' : 'border-transparent text-slate-500 hover:text-slate-800'}`}
          >
            SMS review
            {deviceMessages.length > 0 && (
              <span className="ml-2 rounded-full bg-orange-100 px-2 py-0.5 text-[10px] text-orange-800">
                {deviceMessages.length}
              </span>
            )}
          </button>
        </div>
      )}

      {activeTab === 'payments' && (
        <>
          <div className="flex flex-col gap-3 rounded-xl border border-slate-200 bg-white p-4 lg:flex-row">
            <input
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Search order, customer, phone or reference..."
              className="min-w-0 flex-1 rounded-lg border border-slate-200 px-3 py-2 text-sm outline-none focus:border-brand"
            />
            <select
              value={status}
              onChange={(event) => setStatus(event.target.value as 'all' | PaymentStatus)}
              className="rounded-lg border border-slate-200 px-3 py-2 text-sm outline-none focus:border-brand"
            >
              <option value="all">All statuses</option>
              {paymentStatuses.map((item) => (
                <option key={item} value={item}>{label(item)}</option>
              ))}
            </select>
            <select
              value={method}
              onChange={(event) => setMethod(event.target.value as 'all' | PaymentMethod)}
              className="rounded-lg border border-slate-200 px-3 py-2 text-sm outline-none focus:border-brand"
            >
              <option value="all">All methods</option>
              {paymentMethods.map((item) => (
                <option key={item} value={item}>{label(item)}</option>
              ))}
            </select>
          </div>

          {error && (
            <div className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">
              {error}
            </div>
          )}

          <div className="overflow-hidden rounded-xl border border-slate-200 bg-white">
            {loading ? (
              <div className="p-10 text-center text-sm text-slate-500">Loading payment claims...</div>
            ) : filteredPayments.length === 0 ? (
              <div className="p-10">
                <EmptyState message="No payment claims match these filters." />
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[850px] text-left text-sm">
                  <thead className="bg-slate-50 text-[11px] uppercase tracking-wide text-slate-500">
                    <tr>
                      <th className="px-5 py-3 font-semibold">Order / Customer</th>
                      <th className="px-5 py-3 font-semibold">Method</th>
                      <th className="px-5 py-3 font-semibold">Amount</th>
                      <th className="px-5 py-3 font-semibold">Reference</th>
                      <th className="px-5 py-3 font-semibold">Status</th>
                      <th className="px-5 py-3 font-semibold">Submitted</th>
                      <th className="px-5 py-3 text-right font-semibold">Details</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {filteredPayments.map((payment) => (
                      <tr key={payment.id} className="hover:bg-slate-50/70">
                        <td className="px-5 py-4">
                          <p className="font-semibold text-brand-dark">{payment.order_number}</p>
                          <p className="mt-1 text-xs text-slate-500">{payment.customer.full_name}</p>
                        </td>
                        <td className="px-5 py-4 text-slate-700">{label(payment.method)}</td>
                        <td className="px-5 py-4 font-semibold text-slate-800">
                          {money(payment.amount, payment.currency)}
                        </td>
                        <td className="px-5 py-4 font-mono text-xs text-slate-600">
                          {payment.claimed_reference || '—'}
                        </td>
                        <td className="px-5 py-4">
                          <StatusBadge status={payment.status} />
                        </td>
                        <td className="px-5 py-4 whitespace-nowrap text-xs text-slate-500">
                          {dateTime(payment.created_at)}
                        </td>
                        <td className="px-5 py-4 text-right">
                          <button
                            type="button"
                            onClick={() => openPayment(payment)}
                            className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-semibold text-brand-dark hover:bg-slate-100"
                          >
                            Review
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            {!loading && (
              <div className="border-t border-slate-100 px-5 py-3 text-xs text-slate-500">
                Showing {filteredPayments.length} of {payments.length} loaded claims. The API returns up to 200 claims per request.
              </div>
            )}
          </div>
        </>
      )}

      {activeTab === 'transactions' && isSuperAdmin && (
        <div className="space-y-3">
          <div className="rounded-lg border border-blue-200 bg-blue-50 p-3 text-sm text-blue-800">
            This list includes unmatched transactions and transactions marked for review. Review transactions may already be linked to a payment and need an admin decision.
          </div>

          {transactionError && (
            <div className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">
              {transactionError}
            </div>
          )}

          <div className="overflow-hidden rounded-xl border border-slate-200 bg-white">
            {transactionsLoading ? (
              <div className="p-10 text-center text-sm text-slate-500">Loading bank transactions...</div>
            ) : transactions.length === 0 ? (
              <div className="p-10">
                <EmptyState message="There are no unmatched or review bank transactions." />
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[850px] text-left text-sm">
                  <thead className="bg-slate-50 text-[11px] uppercase tracking-wide text-slate-500">
                    <tr>
                      <th className="px-5 py-3 font-semibold">Reference</th>
                      <th className="px-5 py-3 font-semibold">Method</th>
                      <th className="px-5 py-3 font-semibold">Status</th>
                      <th className="px-5 py-3 font-semibold">Amount</th>
                      <th className="px-5 py-3 font-semibold">Sender</th>
                      <th className="px-5 py-3 font-semibold">Received</th>
                      <th className="px-5 py-3 text-right font-semibold">Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {transactions.map((transaction) => (
                      <tr key={transaction.id} className="hover:bg-slate-50/70">
                        <td className="px-5 py-4 font-mono text-xs text-slate-700">{transaction.reference}</td>
                        <td className="px-5 py-4 text-slate-700">{label(transaction.method)}</td>
                        <td className="px-5 py-4">
                          <span className={
                            transaction.status === 'review'
                              ? 'rounded-full bg-amber-100 px-2.5 py-1 text-xs font-semibold text-amber-800'
                              : 'rounded-full bg-slate-100 px-2.5 py-1 text-xs font-semibold text-slate-700'
                          }>
                            {transaction.status === 'review' ? 'Needs review' : 'Unmatched'}
                          </span>
                        </td>
                        <td className="px-5 py-4 font-semibold text-slate-800">
                          {money(transaction.amount, transaction.currency)}
                        </td>
                        <td className="px-5 py-4">
                          <p className="text-slate-700">{transaction.sender_name || 'Unknown sender'}</p>
                          <p className="mt-1 text-xs text-slate-400">{transaction.sender_phone || transaction.sender_account_hint || '—'}</p>
                        </td>
                        <td className="px-5 py-4 whitespace-nowrap text-xs text-slate-500">
                          {dateTime(transaction.received_at)}
                        </td>
                        <td className="px-5 py-4 text-right">
                          {transaction.status === 'unmatched' ? (
                            <button
                              type="button"
                              onClick={() => {
                                setIgnoreTarget(transaction)
                                setIgnoreReason('')
                                setActionError('')
                              }}
                              className="rounded-lg border border-red-200 px-3 py-1.5 text-xs font-semibold text-red-700 hover:bg-red-50"
                            >
                              Ignore
                            </button>
                          ) : (
                            <span className="text-xs text-amber-700">Review required</span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}

      {activeTab === 'sms-review' && isSuperAdmin && (
        <div className="space-y-3">
          <div className="rounded-lg border border-orange-200 bg-orange-50 p-3 text-sm text-orange-900">
            These are CBE Mobile Banking debit notifications. A sender's debit does not prove
            that the intended CBE Birr account received the money. Do not approve a payment
            based on this SMS alone. Verify the receiver's CBE Birr credit notification and
            the customer's payment claim before making a decision.
          </div>

          {deviceMessagesError && (
            <div className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">
              {deviceMessagesError}
            </div>
          )}

          <div className="overflow-hidden rounded-xl border border-slate-200 bg-white">
            {deviceMessagesLoading ? (
              <div className="p-10 text-center text-sm text-slate-500">
                Loading SMS review messages...
              </div>
            ) : deviceMessages.length === 0 ? (
              <div className="p-10">
                <EmptyState message="There are no CBE Mobile Banking debit messages awaiting review." />
              </div>
            ) : (
              <div className="divide-y divide-slate-100">
                {deviceMessages.map((message) => (
                  <article key={message.id} className="space-y-3 p-5">
                    <div className="flex flex-col justify-between gap-2 sm:flex-row sm:items-start">
                      <div>
                        <p className="font-semibold text-brand-dark">
                          {message.provider ? label(message.provider) : 'Unknown provider'}
                        </p>
                        <p className="mt-1 text-xs text-slate-500">
                          Sender: {message.sender || 'Unknown'} · Received: {dateTime(message.received_at)}
                        </p>
                      </div>
                      <span className="inline-flex w-fit rounded-full bg-orange-100 px-2.5 py-1 text-xs font-semibold text-orange-800">
                        Admin review required
                      </span>
                    </div>

                    {message.detail && (
                      <p className="text-sm text-slate-700">{message.detail}</p>
                    )}

                    <details className="rounded-lg border border-slate-200 bg-slate-50">
                      <summary className="cursor-pointer px-3 py-2 text-sm font-semibold text-brand-dark">
                        View original SMS
                      </summary>
                      <pre className="whitespace-pre-wrap break-words border-t border-slate-200 p-3 text-xs leading-relaxed text-slate-700">
                        {message.body || 'Original SMS body is unavailable.'}
                      </pre>
                    </details>

                    <div className="flex justify-end">
                      <button
                        type="button"
                        onClick={() => void markDeviceMessageReviewed(message.id)}
                        disabled={actionLoading}
                        className="rounded-lg bg-brand px-4 py-2 text-sm font-semibold text-white hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50"
                      >
                        {actionLoading ? 'Saving...' : 'Mark reviewed'}
                      </button>
                    </div>
                  </article>
                ))}
              </div>
            )}
          </div>
          <p className="text-xs text-slate-500">
            Showing up to 200 outgoing debit messages. Use the page refresh button to reload this list.
          </p>
        </div>
      )}

      {(selected || ignoreTarget) && (
        <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-slate-950/50 p-3 backdrop-blur-[2px] sm:p-6">
          <div className="my-auto w-full max-w-3xl overflow-hidden rounded-2xl bg-slate-50 shadow-2xl">
            <div className="flex items-center justify-between border-b border-slate-200 bg-white px-5 py-4">
              <div>
                <p className="text-xs font-medium uppercase tracking-wide text-slate-400">
                  {ignoreTarget ? 'Bank transaction' : 'Payment review'}
                </p>
                <h2 className="mt-1 text-lg font-bold text-brand-dark">
                  {selected?.order_number || (ignoreTarget ? ignoreTarget.reference : '')}
                </h2>
              </div>
              <button
                type="button"
                disabled={actionLoading}
                onClick={() => {
                  closePayment()
                  setIgnoreTarget(null)
                  setActionError('')
                }}
                className="rounded-lg px-3 py-2 text-sm font-semibold text-slate-500 hover:bg-slate-100"
              >
                Close
              </button>
            </div>

            <div className="max-h-[78vh] space-y-4 overflow-y-auto p-4 sm:p-5">
              {selected && (
                <>
                  <div className="grid gap-3 sm:grid-cols-3">
                    <div className="rounded-xl border border-slate-200 bg-white p-4">
                      <p className="text-xs text-slate-500">Claimed amount</p>
                      <p className="mt-1 text-lg font-bold text-brand-dark">{money(selected.amount, selected.currency)}</p>
                    </div>
                    <div className="rounded-xl border border-slate-200 bg-white p-4">
                      <p className="text-xs text-slate-500">Payment method</p>
                      <p className="mt-1 font-bold text-brand-dark">{label(selected.method)}</p>
                    </div>
                    <div className="rounded-xl border border-slate-200 bg-white p-4">
                      <p className="text-xs text-slate-500">Current status</p>
                      <div className="mt-2"><StatusBadge status={selected.status} /></div>
                    </div>
                  </div>

                  <Section title="Customer">
                    <p className="font-semibold text-slate-800">{selected.customer.full_name}</p>
                    <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-2 text-xs">
                      <dt className="text-slate-400">Telegram ID</dt>
                      <dd className="text-slate-700">{selected.customer.telegram_id ?? '—'}</dd>
                      <dt className="text-slate-400">Username</dt>
                      <dd className="text-slate-700">{selected.customer.telegram_username ? `@${selected.customer.telegram_username}` : '—'}</dd>
                      <dt className="text-slate-400">Phone</dt>
                      <dd className="text-slate-700">{selected.customer.phone ?? '—'}</dd>
                    </dl>
                  </Section>

                  <Section title="Payment claim details">
                    <dl className="grid grid-cols-2 gap-x-4 gap-y-3 text-xs sm:grid-cols-3">
                      <dt className="text-slate-400">Claimed reference</dt>
                      <dd className="col-span-2 break-all font-mono text-slate-700 sm:col-span-2">{selected.claimed_reference || '—'}</dd>
                      <dt className="text-slate-400">Payer name</dt>
                      <dd className="col-span-2 text-slate-700 sm:col-span-2">{selected.payer_name || '—'}</dd>
                      <dt className="text-slate-400">Payer phone</dt>
                      <dd className="col-span-2 text-slate-700 sm:col-span-2">{selected.payer_phone || '—'}</dd>
                      <dt className="text-slate-400">Payer account</dt>
                      <dd className="col-span-2 text-slate-700 sm:col-span-2">{selected.payer_account || '—'}</dd>
                      <dt className="text-slate-400">Submitted</dt>
                      <dd className="col-span-2 text-slate-700 sm:col-span-2">{dateTime(selected.created_at)}</dd>
                      <dt className="text-slate-400">Verification</dt>
                      <dd className="col-span-2 text-slate-700 sm:col-span-2">{selected.verification_method ? label(selected.verification_method) : 'Not verified'}</dd>
                    </dl>
                    {selected.proof_url && (
                      <a
                        href={selected.proof_url}
                        target="_blank"
                        rel="noreferrer"
                        className="mt-4 inline-flex rounded-lg border border-brand/20 bg-blue-50 px-3 py-2 text-xs font-semibold text-brand hover:bg-blue-100"
                      >
                        Open payment proof
                      </a>
                    )}
                  </Section>

                  {(selected.review_reason || selected.admin_note) && (
                    <Section title="Review notes">
                      {selected.review_reason && (
                        <p className="text-sm text-slate-700">
                          <span className="font-semibold">Review reason:</span> {selected.review_reason}
                        </p>
                      )}
                      {selected.admin_note && (
                        <p className="mt-2 whitespace-pre-wrap text-sm text-slate-700">
                          <span className="font-semibold">Admin note:</span> {selected.admin_note}
                        </p>
                      )}
                    </Section>
                  )}

                  {canReview && (
                    <>
                      {isSuperAdmin && (
                        <Section title="Bank transaction evidence">
                          <p className="mb-3 text-xs text-slate-500">
                            You may approve using an unmatched transaction or an eligible review transaction. Transactions linked to another payment cannot be selected.
                          </p>
                          <select
                            value={selectedTransactionId}
                            onChange={(event) => setSelectedTransactionId(event.target.value)}
                            className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm outline-none focus:border-brand"
                          >
                            <option value="">No transaction selected</option>
                            {transactions
                              .filter(
                                (transaction) =>
                                  transaction.payment_id === null ||
                                  transaction.payment_id === selected.id,
                              )
                              .map((transaction) => (
                                <option key={transaction.id} value={transaction.id}>
                                  {transaction.reference} — {money(transaction.amount, transaction.currency)} — {label(transaction.method)} — {transaction.status === 'review' ? 'Needs review' : 'Unmatched'}
                                </option>
                              ))}
                          </select>
                          {selectedTransactionId && (
                            <p className="mt-2 text-xs text-amber-700">
                              The selected transaction will be linked to this payment if approval succeeds.
                            </p>
                          )}
                        </Section>
                      )}

                      <Section title="Approval note">
                        <textarea
                          value={actionNote}
                          onChange={(event) => setActionNote(event.target.value)}
                          rows={3}
                          maxLength={500}
                          placeholder="Required when approving without bank evidence. Explain any amount or currency mismatch."
                          className="w-full rounded-lg border border-slate-200 px-3 py-2 text-sm outline-none focus:border-brand"
                        />
                      </Section>

                      <Section title="Reject payment claim">
                        <textarea
                          value={rejectReason}
                          onChange={(event) => setRejectReason(event.target.value)}
                          rows={2}
                          maxLength={500}
                          placeholder="Explain why this payment claim is rejected..."
                          className="w-full rounded-lg border border-slate-200 px-3 py-2 text-sm outline-none focus:border-brand"
                        />
                      </Section>
                    </>
                  )}
                </>
              )}

              {ignoreTarget && (
                <>
                  <Section title="Transaction details">
                    <dl className="grid grid-cols-2 gap-x-4 gap-y-3 text-xs">
                      <dt className="text-slate-400">Reference</dt>
                      <dd className="break-all font-mono text-slate-700">{ignoreTarget.reference}</dd>
                      <dt className="text-slate-400">Amount</dt>
                      <dd className="font-semibold text-slate-800">{money(ignoreTarget.amount, ignoreTarget.currency)}</dd>
                      <dt className="text-slate-400">Method</dt>
                      <dd className="text-slate-700">{label(ignoreTarget.method)}</dd>
                      <dt className="text-slate-400">Sender</dt>
                      <dd className="text-slate-700">{ignoreTarget.sender_name || 'Unknown'}</dd>
                      <dt className="text-slate-400">Sender phone</dt>
                      <dd className="text-slate-700">{ignoreTarget.sender_phone || '—'}</dd>
                      <dt className="text-slate-400">Received</dt>
                      <dd className="text-slate-700">{dateTime(ignoreTarget.received_at)}</dd>
                    </dl>
                    <div className="mt-4 rounded-lg bg-slate-50 p-3">
                      <p className="mb-1 text-xs font-semibold text-slate-500">Original bank message</p>
                      <p className="whitespace-pre-wrap text-xs text-slate-700">{ignoreTarget.raw_message}</p>
                    </div>
                  </Section>

                  <Section title="Reason for ignoring">
                    <textarea
                      value={ignoreReason}
                      onChange={(event) => setIgnoreReason(event.target.value)}
                      rows={3}
                      maxLength={500}
                      placeholder="Explain why this transaction should be ignored..."
                      className="w-full rounded-lg border border-slate-200 px-3 py-2 text-sm outline-none focus:border-brand"
                    />
                  </Section>
                </>
              )}

              {actionError && (
                <div className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">
                  {actionError}
                </div>
              )}

              {selected && (
                <div className="flex flex-wrap justify-end gap-2 border-t border-slate-200 pt-4">
                  {canReview && (
                    <>
                      <button
                        type="button"
                        disabled={actionLoading}
                        onClick={() => void rematchPayment()}
                        className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-100 disabled:opacity-50"
                      >
                        Rematch
                      </button>
                      <button
                        type="button"
                        disabled={actionLoading}
                        onClick={() => void rejectPayment()}
                        className="rounded-lg border border-red-200 bg-white px-4 py-2 text-sm font-semibold text-red-700 hover:bg-red-50 disabled:opacity-50"
                      >
                        Reject claim
                      </button>
                      <button
                        type="button"
                        disabled={actionLoading}
                        onClick={() => void approvePayment()}
                        className="rounded-lg bg-emerald-600 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
                      >
                        {actionLoading ? 'Processing...' : 'Approve payment'}
                      </button>
                    </>
                  )}
                </div>
              )}

              {ignoreTarget && (
                <div className="flex justify-end gap-2 border-t border-slate-200 pt-4">
                  <button
                    type="button"
                    disabled={actionLoading}
                    onClick={() => setIgnoreTarget(null)}
                    className="rounded-lg border border-slate-200 bg-white px-4 py-2 text-sm font-semibold text-slate-600"
                  >
                    Cancel
                  </button>
                  <button
                    type="button"
                    disabled={actionLoading}
                    onClick={() => void ignoreTransaction()}
                    className="rounded-lg bg-red-600 px-4 py-2 text-sm font-semibold text-white hover:bg-red-700 disabled:opacity-50"
                  >
                    {actionLoading ? 'Processing...' : 'Ignore transaction'}
                  </button>
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
