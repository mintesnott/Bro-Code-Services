import { useEffect, useState } from 'react'
import { apiRequest } from '../api/client'
import { useAuth } from '../auth/useAuth'

interface DashboardSummary {
  timezone: string
  generated_at: string
  customers: {
    total: number
    new_today: number
  }
  orders: {
    total: number
    today: number
    status_counts: Record<string, number>
    recent: {
      order_number: string
      customer_name: string
      status: string
      total_amount: string
      currency: string
      created_at: string
    }[]
  }
  payments: {
    verified_payment_count: number
    pending_payment_reviews: number
    matched_bank_receipts: {
      currency: string
      amount: string
    }[]
    manual_overrides: {
      currency: string
      count: number
      approved_expected_amount: string
    }[]
    wallet: {
      total_wallet_customers: number
      customers_with_positive_balance: number
      liability_by_currency: {
        currency: string
        total_balance: string
        account_count: number
      }[]
      verified_deposits_today: {
        currency: string
        method: string
        count: number
        total_amount: string
      }[]
    }
  } | null
}

const statusStyles: Record<string, string> = {
  paid: 'bg-green-500',
  completed: 'bg-emerald-600',
  pending_payment: 'bg-amber-400',
  payment_submitted: 'bg-blue-500',
  processing: 'bg-indigo-500',
  cancelled: 'bg-red-500',
  expired: 'bg-slate-400',
  refunded: 'bg-purple-500',
}

function formatStatus(status: string) {
  return status.replaceAll('_', ' ').replace(/\b\w/g, (letter) =>
    letter.toUpperCase(),
  )
}

function formatNumber(value: number) {
  return new Intl.NumberFormat('en').format(value)
}

function formatMoney(amount: string, currency: string) {
  return `${new Intl.NumberFormat('en', {
    maximumFractionDigits: 2,
  }).format(Number(amount))} ${currency}`
}

function formatDate(value: string) {
  return new Intl.DateTimeFormat('en', {
    dateStyle: 'medium',
    timeStyle: 'short',
    timeZone: 'Africa/Addis_Ababa',
  }).format(new Date(value))
}

function MetricCard({
  label,
  value,
  detail,
  accent,
}: {
  label: string
  value: string
  detail: string
  accent: string
}) {
  return (
    <article className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
      <div className={`mb-4 h-1 w-10 rounded-full ${accent}`} />
      <p className="text-sm font-medium text-slate-500">{label}</p>
      <p className="mt-2 text-3xl font-bold tracking-tight text-brand-dark">
        {value}
      </p>
      <p className="mt-2 text-xs text-slate-400">{detail}</p>
    </article>
  )
}

export default function DashboardPage() {
  const { admin, token } = useAuth()
  const [data, setData] = useState<DashboardSummary | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    let active = true

    async function loadDashboard() {
      if (!token) {
        setLoading(false)
        setError('Your session is unavailable. Please log in again.')
        return
      }

      setLoading(true)
      setError('')

      try {
        const result = await apiRequest<DashboardSummary>(
          '/admin/dashboard/summary',
          {},
          token,
        )

        if (active) setData(result)
      } catch (err) {
        if (active) {
          setError(
            err instanceof Error
              ? err.message
              : 'Unable to load dashboard data.',
          )
        }
      } finally {
        if (active) setLoading(false)
      }
    }

    void loadDashboard()

    return () => {
      active = false
    }
  }, [token])

  const statusEntries = Object.entries(data?.orders.status_counts ?? {})
    .sort((a, b) => b[1] - a[1])

  const statusTotal = statusEntries.reduce(
    (total, [, count]) => total + count,
    0,
  )

  return (
    <div className="space-y-7">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-end">
        <div>
          <p className="text-xs font-bold tracking-widest text-slate-400">
            OVERVIEW
          </p>
          <h2 className="mt-2 text-2xl font-bold text-brand-dark">
            Welcome, {admin?.full_name}
          </h2>
          <p className="mt-1 text-sm text-slate-500">
            Here's what's happening in your workspace.
          </p>
        </div>

        {data && (
          <p className="text-xs text-slate-400">
            Updated {formatDate(data.generated_at)}
          </p>
        )}
      </div>

      {loading && (
        <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
          Loading dashboard data...
        </div>
      )}

      {error && (
        <div className="rounded-xl border border-red-200 bg-red-50 p-5">
          <p className="text-sm font-semibold text-red-700">
            Dashboard could not be loaded
          </p>
          <p className="mt-1 text-sm text-red-600">{error}</p>
          <button
            onClick={() => window.location.reload()}
            className="mt-3 rounded-lg bg-red-700 px-4 py-2 text-xs font-semibold text-white hover:bg-red-800"
          >
            Try again
          </button>
        </div>
      )}

      {data && !loading && (
        <>
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <MetricCard
              label="Total customers"
              value={formatNumber(data.customers.total)}
              detail={`${formatNumber(data.customers.new_today)} new today`}
              accent="bg-blue-600"
            />
            <MetricCard
              label="Total orders"
              value={formatNumber(data.orders.total)}
              detail={`${formatNumber(data.orders.today)} created today`}
              accent="bg-indigo-500"
            />
            <MetricCard
              label="Verified payments"
              value={formatNumber(data.payments?.verified_payment_count ?? 0)}
              detail={
                data.payments
                  ? 'Successfully verified'
                  : 'Financial data unavailable for your role'
              }
              accent="bg-emerald-500"
            />
            <MetricCard
              label="Payment reviews"
              value={data.payments
                ? formatNumber(data.payments.pending_payment_reviews)
                : '—'}
              detail="Awaiting review"
              accent="bg-amber-500"
            />
          </div>

          <div className="grid gap-6 xl:grid-cols-2">
            <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <div className="flex items-center justify-between">
                <div>
                  <h3 className="font-bold text-brand-dark">
                    Order status
                  </h3>
                  <p className="mt-1 text-xs text-slate-400">
                    Distribution across {formatNumber(statusTotal)} orders
                  </p>
                </div>
                <span className="rounded-lg bg-slate-100 px-3 py-1.5 text-xs font-bold text-slate-600">
                  {formatNumber(statusTotal)} total
                </span>
              </div>

              {statusEntries.length === 0 ? (
                <p className="py-10 text-center text-sm text-slate-400">
                  No order data available.
                </p>
              ) : (
                <div className="mt-6 space-y-5">
                  {statusEntries.map(([status, count]) => {
                    const percentage = statusTotal
                      ? (count / statusTotal) * 100
                      : 0

                    return (
                      <div key={status}>
                        <div className="mb-2 flex justify-between text-sm">
                          <span className="font-medium text-slate-600">
                            {formatStatus(status)}
                          </span>
                          <span className="font-semibold text-brand-dark">
                            {formatNumber(count)}
                            <span className="ml-2 text-xs font-normal text-slate-400">
                              {percentage.toFixed(0)}%
                            </span>
                          </span>
                        </div>
                        <div className="h-2 overflow-hidden rounded-full bg-slate-100">
                          <div
                            className={`h-full rounded-full ${
                              statusStyles[status] ?? 'bg-slate-500'
                            }`}
                            style={{ width: `${percentage}%` }}
                          />
                        </div>
                      </div>
                    )
                  })}
                </div>
              )}
            </section>

            <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <h3 className="font-bold text-brand-dark">
                Payment overview
              </h3>
              <p className="mt-1 text-xs text-slate-400">
                Payment verification and received funds
              </p>

              {!data.payments ? (
                <div className="mt-6 rounded-lg bg-slate-50 p-5 text-sm text-slate-500">
                  Financial information is not available for your account.
                </div>
              ) : (
                <div className="mt-5 space-y-4">
                  <div className="rounded-lg bg-emerald-50 p-4">
                    <p className="text-xs font-medium text-emerald-700">
                      Matched bank receipts
                    </p>
                    {data.payments.matched_bank_receipts.length ? (
                      data.payments.matched_bank_receipts.map((receipt) => (
                        <p
                          key={receipt.currency}
                          className="mt-1 text-2xl font-bold text-emerald-800"
                        >
                          {formatMoney(receipt.amount, receipt.currency)}
                        </p>
                      ))
                    ) : (
                      <p className="mt-1 text-lg font-bold text-emerald-800">
                        No matched receipts
                      </p>
                    )}
                  </div>

                  <div>
                    <p className="text-xs font-semibold text-slate-500">
                      Manual overrides
                    </p>
                    {data.payments.manual_overrides.length ? (
                      data.payments.manual_overrides.map((item) => (
                        <div
                          key={item.currency}
                          className="mt-2 flex justify-between rounded-lg bg-amber-50 p-3 text-sm"
                        >
                          <span className="text-amber-800">
                            {item.count} approvals
                          </span>
                          <strong className="text-amber-900">
                            {formatMoney(
                              item.approved_expected_amount,
                              item.currency,
                            )}
                          </strong>
                        </div>
                      ))
                    ) : (
                      <p className="mt-2 text-sm text-slate-400">
                        No manual overrides.
                      </p>
                    )}
                  </div>
                </div>
              )}
            </section>
          </div>

          {data.payments && (
            <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <div>
                <h3 className="font-bold text-brand-dark">Wallet overview</h3>
                <p className="mt-1 text-xs text-slate-400">
                  Current wallet balances and verified deposits today
                </p>
              </div>

              <div className="mt-5 grid gap-4 sm:grid-cols-2">
                <MetricCard
                  label="Wallet customers"
                  value={formatNumber(data.payments.wallet.total_wallet_customers)}
                  detail={`${formatNumber(data.payments.wallet.customers_with_positive_balance)} with a positive balance`}
                  accent="bg-blue-600"
                />
                <article className="rounded-xl border border-slate-100 bg-slate-50 p-5">
                  <p className="text-sm font-medium text-slate-500">
                    Current wallet liability
                  </p>
                  {data.payments.wallet.liability_by_currency.length ? (
                    <div className="mt-3 space-y-2">
                      {data.payments.wallet.liability_by_currency.map((item) => (
                        <div
                          key={item.currency}
                          className="flex items-center justify-between gap-3"
                        >
                          <span className="text-sm text-slate-500">
                            {item.currency}
                          </span>
                          <strong className="text-lg text-brand-dark">
                            {formatMoney(item.total_balance, item.currency)}
                          </strong>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <p className="mt-3 text-sm text-slate-400">
                      No wallet balances.
                    </p>
                  )}
                  <p className="mt-3 text-xs text-slate-400">
                    Outstanding customer balances, by currency
                  </p>
                </article>
              </div>

              <div className="mt-6">
                <h4 className="text-sm font-bold text-brand-dark">
                  Verified deposits today
                </h4>
                {data.payments.wallet.verified_deposits_today.length ? (
                  <div className="mt-3 grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
                    {data.payments.wallet.verified_deposits_today.map((item) => (
                      <article
                        key={`${item.currency}-${item.method}`}
                        className="rounded-lg border border-emerald-100 bg-emerald-50 p-4"
                      >
                        <p className="text-xs font-semibold uppercase tracking-wide text-emerald-700">
                          {formatStatus(item.method)}
                        </p>
                        <p className="mt-2 text-xl font-bold text-emerald-900">
                          {formatMoney(item.total_amount, item.currency)}
                        </p>
                        <p className="mt-1 text-xs text-emerald-700">
                          {formatNumber(item.count)} verified deposit{item.count === 1 ? '' : 's'} · {item.currency}
                        </p>
                      </article>
                    ))}
                  </div>
                ) : (
                  <p className="mt-3 rounded-lg bg-slate-50 p-4 text-sm text-slate-400">
                    No verified wallet deposits today.
                  </p>
                )}
              </div>
            </section>
          )}

          <section className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
            <div className="flex items-center justify-between border-b border-slate-100 px-5 py-4">
              <div>
                <h3 className="font-bold text-brand-dark">Recent orders</h3>
                <p className="mt-1 text-xs text-slate-400">
                  The five latest orders in your workspace
                </p>
              </div>
              <span className="rounded-lg bg-blue-50 px-3 py-1.5 text-xs font-semibold text-brand">
                Latest 5
              </span>
            </div>

            {data.orders.recent.length === 0 ? (
              <p className="p-8 text-center text-sm text-slate-400">
                No recent orders.
              </p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[650px] text-left text-sm">
                  <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-400">
                    <tr>
                      <th className="px-5 py-3 font-semibold">Order</th>
                      <th className="px-5 py-3 font-semibold">Customer</th>
                      <th className="px-5 py-3 font-semibold">Amount</th>
                      <th className="px-5 py-3 font-semibold">Status</th>
                      <th className="px-5 py-3 font-semibold">Date</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {data.orders.recent.map((order) => (
                      <tr
                        key={order.order_number}
                        className="transition hover:bg-slate-50"
                      >
                        <td className="px-5 py-4 font-semibold text-brand">
                          {order.order_number}
                        </td>
                        <td className="px-5 py-4 text-slate-700">
                          {order.customer_name}
                        </td>
                        <td className="px-5 py-4 font-medium text-slate-700">
                          {formatMoney(order.total_amount, order.currency)}
                        </td>
                        <td className="px-5 py-4">
                          <span className="inline-flex rounded-full bg-slate-100 px-2.5 py-1 text-xs font-semibold text-slate-600">
                            {formatStatus(order.status)}
                          </span>
                        </td>
                        <td className="px-5 py-4 text-xs text-slate-500">
                          {formatDate(order.created_at)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </>
      )}
    </div>
  )
}
