import { useEffect, useMemo, useState } from 'react'
import { apiRequest } from '../api/client'
import { useAuth } from '../auth/useAuth'

type DepositStatus = 'pending' | 'needs_review' | 'verified' | 'rejected'

type Tab = 'overview' | 'requests'
type PaymentMethod = 'telebirr' | 'cbe_birr' | 'bank_transfer'

interface Deposit {
  id: string
  customer_id: string
  customer_full_name: string
  customer_telegram_id: number | null
  customer_telegram_username: string | null
  customer_phone: string | null
  receiving_account_label: string | null
  amount: string
  currency: string
  method: PaymentMethod
  status: DepositStatus
  receiving_account_id: string | null
  claimed_reference: string | null
  payer_name: string | null
  payer_phone: string | null
  proof_url: string | null
  verification_method: string | null
  review_reason: string | null
  admin_note: string | null
  reviewed_by: string | null
  reviewed_at: string | null
  created_at: string
  verified_at: string | null
}

interface BankTransaction {
  id: string
  method: PaymentMethod
  reference: string
  amount: string
  currency: string
  received_at: string
  payment_id: string | null
  receiving_account_id: string | null
}

interface WalletReceivingAccountSummary {
  receiving_account_id: string | null
  receiving_account_label: string
  verified_amount: string
  transaction_count: number
}

interface WalletSummary {
  total_customer_liability: string
  customers_with_positive_balance: number
  total_verified_incoming_funds: string
  total_wallet_customers: number
  receiving_accounts: WalletReceivingAccountSummary[]
}

interface WalletCustomer {
  wallet_account_id: string
  customer_id: string
  customer_full_name: string
  customer_telegram_id: number | null
  customer_telegram_username: string | null
  customer_phone: string | null
  balance: string
  currency: string
}

interface WalletCustomerPage {
  items: WalletCustomer[]
  total: number
  limit: number
  offset: number
}

const statuses: Array<'all' | DepositStatus> = [
  'all', 'pending', 'needs_review', 'verified', 'rejected',
]

function label(value: string) {
  return value.replaceAll('_', ' ').replace(/\b\w/g, (c) => c.toUpperCase())
}

function money(amount: string, currency: string) {
  return `${new Intl.NumberFormat('en', { maximumFractionDigits: 2 }).format(Number(amount))} ${currency}`
}

function dateTime(value: string | null) {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return '—'
  return new Intl.DateTimeFormat('en', {
    dateStyle: 'medium',
    timeStyle: 'short',
    timeZone: 'Africa/Addis_Ababa',
  }).format(date)
}

const statusStyle: Record<DepositStatus, string> = {
  pending: 'bg-amber-50 text-amber-700',
  needs_review: 'bg-orange-50 text-orange-700',
  verified: 'bg-emerald-50 text-emerald-700',
  rejected: 'bg-red-50 text-red-700',
}

export default function WalletPage() {
  const { token, admin } = useAuth()
  const isSuperAdmin = admin?.role === 'super_admin'
  const canManageWallet = isSuperAdmin || admin?.role === 'admin'

  const [tab, setTab] = useState<Tab>('overview')

  const [deposits, setDeposits] = useState<Deposit[]>([])
  const [transactions, setTransactions] = useState<BankTransaction[]>([])
  const [status, setStatus] = useState<'all' | DepositStatus>('all')
  const [search, setSearch] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [transactionError, setTransactionError] = useState('')
  const [reload, setReload] = useState(0)
  const [walletSummary, setWalletSummary] = useState<WalletSummary | null>(null)
  const [summaryError, setSummaryError] = useState('')
  const [walletCustomers, setWalletCustomers] = useState<WalletCustomerPage | null>(null)
  const [customerSearch, setCustomerSearch] = useState('')
  const [customerPage, setCustomerPage] = useState(0)
  const [customersLoading, setCustomersLoading] = useState(false)
  const [customersError, setCustomersError] = useState('')

  const [selected, setSelected] = useState<Deposit | null>(null)
  const [action, setAction] = useState<'approve' | 'reject' | null>(null)
  const [transactionId, setTransactionId] = useState('')
  const [note, setNote] = useState('')
  const [reason, setReason] = useState('')
  const [actionError, setActionError] = useState('')
  const [saving, setSaving] = useState(false)

  const refreshData = () => {
    setLoading(true)
    setError('')
    setTransactionError('')
    setReload((value) => value + 1)
  }

  const changeStatus = (nextStatus: 'all' | DepositStatus) => {
    setLoading(true)
    setError('')
    setStatus(nextStatus)
  }

  useEffect(() => {
    if (!token || !canManageWallet || tab !== 'requests') return
    let active = true

    const query = status === 'all' ? '' : `&status=${status}`
    apiRequest<Deposit[]>(`/admin/wallet-deposits?limit=200${query}`, {}, token)
      .then((result) => { if (active) setDeposits(result) })
      .catch((err: unknown) => {
        if (active) setError(err instanceof Error ? err.message : 'Unable to load deposits.')
      })
      .finally(() => { if (active) setLoading(false) })

    return () => { active = false }
  }, [token, status, reload, canManageWallet, tab])

  useEffect(() => {
    if (!token || !canManageWallet || tab !== 'requests') return
    let active = true

    Promise.all([
      apiRequest<BankTransaction[]>('/admin/bank-transactions?status=unmatched&limit=200', {}, token),
      apiRequest<BankTransaction[]>('/admin/bank-transactions?status=review&limit=200', {}, token),
    ])
      .then(([unmatched, review]) => {
        if (!active) return
        const unique = new Map<string, BankTransaction>()
        for (const tx of [...unmatched, ...review]) {
          if (!tx.payment_id) unique.set(tx.id, tx)
        }
        setTransactions([...unique.values()])
      })
      .catch((err: unknown) => {
        if (active) setTransactionError(err instanceof Error ? err.message : 'Unable to load bank transactions.')
      })

    return () => { active = false }
  }, [token, reload, canManageWallet, tab])

  useEffect(() => {
    if (!token || !canManageWallet || tab !== 'overview') return
    let active = true

    apiRequest<WalletSummary>('/admin/wallet-summary', {}, token)
      .then((result) => {
        if (active) {
          setWalletSummary(result)
          setSummaryError('')
        }
      })
      .catch((err: unknown) => {
        if (active) setSummaryError(err instanceof Error ? err.message : 'Unable to load wallet summary.')
      })

    return () => { active = false }
  }, [token, reload, canManageWallet, tab])

  useEffect(() => {
    if (!token || !canManageWallet || tab !== 'overview') return
    let active = true

    const timer = window.setTimeout(() => {
      setCustomersLoading(true)
      setCustomersError('')

      const params = new URLSearchParams({
        limit: '50',
        offset: String(customerPage * 50),
      })
      if (customerSearch.trim()) params.set('search', customerSearch.trim())

      apiRequest<WalletCustomerPage>(`/admin/wallet-customers?${params.toString()}`, {}, token)
        .then((result) => { if (active) setWalletCustomers(result) })
        .catch((err: unknown) => {
          if (active) setCustomersError(err instanceof Error ? err.message : 'Unable to load wallet customers.')
        })
        .finally(() => { if (active) setCustomersLoading(false) })
    }, 250)

    return () => {
      active = false
      window.clearTimeout(timer)
    }
  }, [token, reload, canManageWallet, customerSearch, customerPage, tab])

  const visibleDeposits = useMemo(() => {
    const term = search.trim().toLowerCase()
    if (!term) return deposits
    return deposits.filter((deposit) => [
      deposit.customer_full_name,
      deposit.customer_telegram_id?.toString() ?? '',
      deposit.claimed_reference ?? '',
      deposit.payer_name ?? '',
      deposit.payer_phone ?? '',
      deposit.id,
    ].some((value) => value.toLowerCase().includes(term)))
  }, [deposits, search])

  // Manual review must also show transactions with customer-entered
  // amount or payment-method mistakes.
  const eligibleTransactions = transactions
  const selectedTransaction = eligibleTransactions.find((tx) => tx.id === transactionId) ?? null

  const transactionDiscrepancies = useMemo(() => {
    if (!selected || !selectedTransaction) return []

    const discrepancies: string[] = []
    if (Number(selectedTransaction.amount) !== Number(selected.amount)) discrepancies.push('amount')
    if (selectedTransaction.method !== selected.method) discrepancies.push('payment method')
    if (selectedTransaction.currency !== selected.currency) discrepancies.push('currency')
    if (selected.receiving_account_id && selectedTransaction.receiving_account_id
      && selectedTransaction.receiving_account_id !== selected.receiving_account_id) {
      discrepancies.push('receiving account')
    }
    return discrepancies
  }, [selected, selectedTransaction])

  const requiresEvidenceOverride = !transactionId || transactionDiscrepancies.length > 0
  const overrideNoteValid = note.trim().length >= 5
  const approvalBlocked = action === 'approve' && requiresEvidenceOverride
    && (!isSuperAdmin || !overrideNoteValid)

  function openAction(deposit: Deposit, next: 'approve' | 'reject') {
    setSelected(deposit)
    setAction(next)
    setTransactionId('')
    setNote('')
    setReason('')
    setActionError('')
  }

  function closeAction() {
    if (saving) return
    setSelected(null)
    setAction(null)
  }

  async function submitAction(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!selected || !action || !token) return

    const cleanNote = note.trim()
    const cleanReason = reason.trim()

    if (action === 'reject' && cleanReason.length < 3) {
      setActionError('Rejection reason must contain at least 3 characters.')
      return
    }

    if (action === 'approve' && requiresEvidenceOverride &&
      (!isSuperAdmin || cleanNote.length < 5)) {
      setActionError(isSuperAdmin
        ? 'An evidence override requires a note of at least 5 characters.'
        : 'This transaction has discrepancies. A super-admin must review and approve it.')
      return
    }

    setSaving(true)
    setActionError('')

    try {
      if (action === 'approve') {
        await apiRequest<Deposit>(
          `/admin/wallet-deposits/${selected.id}/approve`,
          {
            method: 'POST',
            body: JSON.stringify({
              ...(transactionId ? { bank_transaction_id: transactionId } : {}),
              ...(cleanNote ? { note: cleanNote } : {}),
            }),
          },
          token,
        )
      } else {
        await apiRequest<Deposit>(
          `/admin/wallet-deposits/${selected.id}/reject`,
          {
            method: 'POST',
            body: JSON.stringify({ reason: cleanReason }),
          },
          token,
        )
      }

      setSelected(null)
      setAction(null)
      refreshData()
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Action failed.')
    } finally {
      setSaving(false)
    }
  }

  if (!canManageWallet) {
    return (
      <p role="alert" className="rounded-lg bg-red-50 p-4 text-sm text-red-700">
        You do not have permission to manage wallet deposits.
      </p>
    )
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="text-sm text-slate-500">Monitor wallet finances and manage customer funding requests.</p>
          <p className="mt-1 text-xs text-slate-400">
            Review incoming funds separately from customer wallet balances.
          </p>
        </div>
        <button
          type="button"
          onClick={refreshData}
          className="rounded-lg border border-slate-300 px-3 py-2 text-sm font-semibold"
        >
          Refresh
        </button>
      </div>

      <div className="flex flex-wrap gap-2 border-b border-slate-200">
        {([
          ['overview', 'Wallet Overview'],
          ['requests', 'Deposit Requests'],
        ] as const).map(([value, title]) => (
          <button
            key={value}
            type="button"
            aria-pressed={tab === value}
            onClick={() => setTab(value)}
            className={`shrink-0 border-b-2 px-4 py-3 text-sm font-semibold ${
              tab === value
                ? 'border-brand text-brand'
                : 'border-transparent text-slate-500 hover:text-slate-800'
            }`}
          >
            {title}
          </button>
        ))}
      </div>

      {tab === 'overview' && (
        <div className="space-y-6">
      <section className="space-y-3">
        <h2 className="text-lg font-bold text-brand-dark">Financial overview</h2>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {[
            {
              title: 'Customer wallet liability',
              value: walletSummary ? money(walletSummary.total_customer_liability, 'ETB') : '—',
              detail: 'Sum of positive customer balances',
            },
            {
              title: 'Customers with positive balances',
              value: walletSummary?.customers_with_positive_balance.toLocaleString('en') ?? '—',
              detail: 'Customers currently owed wallet funds',
            },
            {
              title: 'Verified incoming funds',
              value: walletSummary ? money(walletSummary.total_verified_incoming_funds, 'ETB') : '—',
              detail: 'Matched bank receipts for verified wallet deposits',
            },
            {
              title: 'Total wallet customers',
              value: walletSummary?.total_wallet_customers.toLocaleString('en') ?? '—',
              detail: 'Customers with a wallet account',
            },
          ].map((item) => (
            <article key={item.title} className="rounded-xl border border-slate-200 bg-white p-4">
              <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">{item.title}</p>
              <p className="mt-2 text-2xl font-bold text-brand-dark">{item.value}</p>
              <p className="mt-1 text-xs text-slate-500">{item.detail}</p>
            </article>
          ))}
        </div>
        <p className="rounded-lg border border-blue-100 bg-blue-50 p-3 text-xs text-blue-900">
          Wallet liability is the amount owed to customers. Verified incoming funds are independently matched bank receipts.
          These are separate financial measures and must not be added together.
        </p>
        {summaryError && <p role="alert" className="text-sm text-red-700">{summaryError}</p>}
      </section>

      <section className="rounded-xl border border-slate-200 bg-white p-4">
        <h2 className="font-bold text-brand-dark">Receiving-account reconciliation</h2>
        <p className="mt-1 text-xs text-slate-500">
          Verified bank receipts linked to verified wallet deposits.
        </p>
        {walletSummary?.receiving_accounts.length ? (
          <div className="mt-3 overflow-x-auto">
            <table className="w-full min-w-[420px] text-left text-sm">
              <thead className="border-b text-xs text-slate-500">
                <tr>
                  <th className="px-3 py-2 font-semibold">Receiving account</th>
                  <th className="px-3 py-2 text-right font-semibold">Verified amount</th>
                  <th className="px-3 py-2 text-right font-semibold">Transactions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {walletSummary.receiving_accounts.map((account) => (
                  <tr key={account.receiving_account_id ?? 'unassigned'}>
                    <td className="px-3 py-3 font-medium text-slate-800">{account.receiving_account_label}</td>
                    <td className="px-3 py-3 text-right font-semibold">{money(account.verified_amount, 'ETB')}</td>
                    <td className="px-3 py-3 text-right">{account.transaction_count.toLocaleString('en')}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="mt-3 rounded-lg bg-slate-50 p-4 text-sm text-slate-500">
            {walletSummary ? 'No verified wallet receipts are linked to receiving accounts yet.' : 'Loading receiving-account totals...'}
          </p>
        )}
      </section>

      <section className="overflow-hidden rounded-xl border border-slate-200 bg-white">
        <div className="border-b p-4">
          <h2 className="font-bold text-brand-dark">Customer balances</h2>
          <p className="mt-1 text-xs text-slate-500">
            Search wallet accounts by customer name, Telegram ID, username, or phone.
          </p>
          <input
            type="search"
            aria-label="Search wallet customers"
            value={customerSearch}
            onChange={(event) => {
              setCustomerSearch(event.target.value)
              setCustomerPage(0)
            }}
            placeholder="Search wallet customers..."
            className="mt-3 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
          />
        </div>
        {customersError && <p role="alert" className="m-4 rounded-lg bg-red-50 p-3 text-sm text-red-700">{customersError}</p>}
        {customersLoading ? (
          <p className="p-8 text-center text-sm text-slate-500">Loading customer balances...</p>
        ) : walletCustomers?.items.length ? (
          <>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[650px] text-left text-sm">
                <thead className="border-b bg-slate-50 text-xs text-slate-500">
                  <tr>
                    <th className="px-4 py-3 font-semibold">Customer</th>
                    <th className="px-4 py-3 font-semibold">Telegram</th>
                    <th className="px-4 py-3 font-semibold">Phone</th>
                    <th className="px-4 py-3 text-right font-semibold">Balance</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {walletCustomers.items.map((customer) => (
                    <tr key={customer.wallet_account_id}>
                      <td className="px-4 py-3 font-medium text-slate-800">{customer.customer_full_name}</td>
                      <td className="px-4 py-3 text-slate-600">
                        {customer.customer_telegram_username
                          ? `@${customer.customer_telegram_username}`
                          : customer.customer_telegram_id ?? '—'}
                      </td>
                      <td className="px-4 py-3 text-slate-600">{customer.customer_phone || '—'}</td>
                      <td className="px-4 py-3 text-right font-semibold">{money(customer.balance, 'ETB')}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="flex flex-wrap items-center justify-between gap-3 border-t p-4">
              <p className="text-xs text-slate-500">
                Showing {walletCustomers.offset + 1}–{walletCustomers.offset + walletCustomers.items.length}
                {' '}of {walletCustomers.total.toLocaleString('en')} wallet customers
              </p>
              <div className="flex gap-2">
                <button
                  type="button"
                  disabled={customerPage === 0}
                  onClick={() => setCustomerPage((page) => Math.max(0, page - 1))}
                  className="rounded-lg border px-3 py-1.5 text-xs font-semibold disabled:opacity-40"
                >
                  Previous
                </button>
                <button
                  type="button"
                  disabled={(customerPage + 1) * 50 >= walletCustomers.total}
                  onClick={() => setCustomerPage((page) => page + 1)}
                  className="rounded-lg border px-3 py-1.5 text-xs font-semibold disabled:opacity-40"
                >
                  Next
                </button>
              </div>
            </div>
          </>
        ) : (
          <p className="p-8 text-center text-sm text-slate-500">
            {customersError ? 'Customer balances could not be loaded.' : 'No wallet customers found.'}
          </p>
        )}
      </section>

        </div>
      )}

      {tab === 'requests' && (
        <div className="space-y-4">
      <section className="rounded-xl border border-slate-200 bg-white p-4">
        <div className="flex flex-wrap gap-2">
          {statuses.map((item) => (
            <button
              key={item}
              type="button"
              aria-pressed={status === item}
              onClick={() => changeStatus(item)}
              className={`rounded-full px-3 py-1.5 text-xs font-semibold ${
                status === item ? 'bg-brand-dark text-white' : 'bg-slate-100 text-slate-600'
              }`}
            >
              {item === 'all' ? 'All deposits' : label(item)}
            </button>
          ))}
        </div>
        <input
          type="search"
          aria-label="Search wallet deposits"
          value={search}
          onChange={(event) => setSearch(event.target.value)}
          placeholder="Search customer, Telegram ID, reference..."
          className="mt-3 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
        />
      </section>

      {error && <p role="alert" className="rounded-lg bg-red-50 p-3 text-sm text-red-700">{error}</p>}

      {loading ? (
        <p className="rounded-xl border bg-white p-10 text-center text-sm text-slate-500">
          Loading wallet deposits...
        </p>
      ) : visibleDeposits.length === 0 ? (
        <p className="rounded-xl border border-dashed bg-slate-50 p-10 text-center text-sm text-slate-500">
          No wallet deposits found.
        </p>
      ) : (
        <div className="space-y-4">
          {visibleDeposits.map((deposit) => {
            const actionable = deposit.status === 'pending' || deposit.status === 'needs_review'
            return (
              <article key={deposit.id} className="overflow-hidden rounded-xl border border-slate-200 bg-white">
                <header className="flex flex-wrap items-center justify-between gap-3 border-b p-4">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <h2 className="font-bold text-brand-dark">{deposit.customer_full_name}</h2>
                      <span className={`rounded-full px-2.5 py-1 text-xs font-semibold ${statusStyle[deposit.status]}`}>
                        {label(deposit.status)}
                      </span>
                    </div>
                    <p className="mt-1 text-xs text-slate-500">
                      {deposit.customer_telegram_username
                        ? `@${deposit.customer_telegram_username} · `
                        : ''}
                      {deposit.customer_telegram_id
                        ? `Telegram ID: ${deposit.customer_telegram_id} · `
                        : ''}
                      {deposit.customer_phone ? `${deposit.customer_phone} · ` : ''}
                      {dateTime(deposit.created_at)}
                    </p>
                  </div>
                  <div>
                    <p className="text-xl font-bold text-brand-dark">{money(deposit.amount, deposit.currency)}</p>
                    <p className="text-right text-xs text-slate-500">{label(deposit.method)}</p>
                  </div>
                </header>

                <dl className="grid grid-cols-1 gap-4 p-4 sm:grid-cols-2 lg:grid-cols-3">
                  {([
                    ['Claimed reference', deposit.claimed_reference],
                    ['Receiving account', deposit.receiving_account_label ?? 'Unassigned'],
                    ['Verification method', deposit.verification_method ? label(deposit.verification_method) : null],
                    ['Verified at', dateTime(deposit.verified_at)],
                    ['Review reason', deposit.review_reason],
                    ['Admin note', deposit.admin_note],
                    ['Reviewed at', dateTime(deposit.reviewed_at)],
                    ['Customer ID', deposit.customer_id],
                    ['Deposit ID', deposit.id],
                  ] as const).map(([name, value]) => (
                    <div key={name}>
                      <dt className="text-xs text-slate-500">{name}</dt>
                      <dd className="mt-1 break-words text-sm text-slate-800">{value || '—'}</dd>
                    </div>
                  ))}
                  <div>
                    <dt className="text-xs text-slate-500">Payment proof</dt>
                    <dd className="mt-1 text-sm">
                      {deposit.proof_url
                        ? <a href={deposit.proof_url} target="_blank" rel="noreferrer" className="font-semibold text-brand underline">Open proof</a>
                        : '—'}
                    </dd>
                  </div>
                </dl>

                {actionable && (
                  <footer className="flex justify-end gap-2 border-t bg-slate-50 p-4">
                    <button
                      type="button"
                      onClick={() => openAction(deposit, 'reject')}
                      className="rounded-lg border border-red-200 px-4 py-2 text-sm font-semibold text-red-700"
                    >
                      Reject
                    </button>
                    <button
                      type="button"
                      onClick={() => openAction(deposit, 'approve')}
                      className="rounded-lg bg-emerald-600 px-4 py-2 text-sm font-semibold text-white"
                    >
                      Approve deposit
                    </button>
                  </footer>
                )}
              </article>
            )
          })}
        </div>
      )}

        </div>
      )}

      {action && selected && (
        <div
          className="fixed inset-0 z-50 grid place-items-center overflow-y-auto bg-slate-950/50 p-4"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget) closeAction()
          }}
        >
          <section
            role="dialog"
            aria-modal="true"
            aria-labelledby="wallet-action-title"
            className="my-8 w-full max-w-xl rounded-2xl bg-white p-5 shadow-xl"
          >
            <h2 id="wallet-action-title" className="text-lg font-bold text-brand-dark">
              {action === 'approve' ? 'Approve wallet deposit' : 'Reject wallet deposit'}
            </h2>
            <p className="mt-1 text-sm text-slate-500">
              {selected.customer_full_name} · {money(selected.amount, selected.currency)}
            </p>

            <form onSubmit={(event) => void submitAction(event)} className="mt-5 space-y-4">
              {action === 'approve' ? (
                <>
                  <div>
                    <label htmlFor="wallet-transaction" className="mb-1 block text-sm font-semibold">
                      Bank transaction evidence
                    </label>
                    <select
                      id="wallet-transaction"
                      value={transactionId}
                      onChange={(event) => setTransactionId(event.target.value)}
                      className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                    >
                      <option value="">No transaction selected</option>
                      {eligibleTransactions.map((tx) => {
                        const differences = [
                          Number(tx.amount) !== Number(selected.amount) ? 'amount differs' : '',
                          tx.method !== selected.method ? 'method differs' : '',
                          tx.currency !== selected.currency ? 'currency differs' : '',
                          selected.receiving_account_id && tx.receiving_account_id
                            && tx.receiving_account_id !== selected.receiving_account_id
                            ? 'receiving account differs' : '',
                        ].filter(Boolean)
                        return (
                          <option key={tx.id} value={tx.id}>
                            {tx.reference} · {money(tx.amount, tx.currency)} · {label(tx.method)}
                            {` · ${dateTime(tx.received_at)}`}
                            {differences.length ? ` · ${differences.join(', ')}` : ''}
                          </option>
                        )
                      })}
                    </select>
                    {transactionError && <p className="mt-1 text-xs text-red-600">{transactionError}</p>}
                    {!transactionError && eligibleTransactions.length === 0 && (
                      <p className="mt-1 text-xs text-slate-500">No unmatched or review bank transactions are available.</p>
                    )}
                  </div>
                  {selectedTransaction && transactionDiscrepancies.length > 0 && (
                    <div role="alert" className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
                      <p className="font-semibold">Transaction details differ from the deposit</p>
                      <p className="mt-1">Different: {transactionDiscrepancies.join(', ')}.</p>
                      {isSuperAdmin
                        ? <p className="mt-1">A super-admin override note of at least 5 characters is required. Verify the actual transfer before approving.</p>
                        : <p className="mt-1">A super-admin must review this transaction before the deposit can be approved.</p>}
                    </div>
                  )}
                  <div>
                    <label htmlFor="wallet-note" className="mb-1 block text-sm font-semibold">
                      Admin note {isSuperAdmin && requiresEvidenceOverride ? '(required for evidence override)' : '(optional)'}
                    </label>
                    <textarea
                      id="wallet-note"
                      value={note}
                      onChange={(event) => setNote(event.target.value)}
                      maxLength={500}
                      rows={3}
                      className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                    />
                    {isSuperAdmin && requiresEvidenceOverride && (
                      <p className="mt-1 text-xs text-amber-700">
                        An evidence override note of at least 5 characters is required.
                      </p>
                    )}
                  </div>
                  <p className="rounded-lg bg-amber-50 p-3 text-xs text-amber-800">
                    Approval credits {money(selected.amount, selected.currency)} to the customer's wallet.
                  </p>
                </>
              ) : (
                <div>
                  <label htmlFor="wallet-reason" className="mb-1 block text-sm font-semibold">
                    Rejection reason
                  </label>
                  <textarea
                    id="wallet-reason"
                    value={reason}
                    onChange={(event) => setReason(event.target.value)}
                    minLength={3}
                    maxLength={500}
                    required
                    rows={4}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>
              )}

              {actionError && <p role="alert" className="rounded-lg bg-red-50 p-3 text-sm text-red-700">{actionError}</p>}

              <div className="flex justify-end gap-2 border-t pt-4">
                <button type="button" onClick={closeAction} disabled={saving} className="rounded-lg border px-4 py-2 text-sm">
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={saving || approvalBlocked}
                  className={`rounded-lg px-4 py-2 text-sm font-semibold text-white disabled:opacity-50 ${
                    action === 'approve' ? 'bg-emerald-600' : 'bg-red-600'
                  }`}
                >
                  {saving ? 'Submitting...' : action === 'approve' ? 'Confirm approval' : 'Confirm rejection'}
                </button>
              </div>
            </form>
          </section>
        </div>
      )}
    </div>
  )
}
