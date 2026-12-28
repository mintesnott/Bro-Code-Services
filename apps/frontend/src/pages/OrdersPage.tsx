import { useEffect, useMemo, useState } from 'react'
import { apiRequest } from '../api/client'
import { useAuth } from '../auth/useAuth'

type OrderStatus =
  | 'pending_payment'
  | 'payment_submitted'
  | 'paid'
  | 'processing'
  | 'completed'
  | 'cancelled'
  | 'expired'
  | 'refunded'

type FulfillmentStatus = 'pending' | 'processing' | 'delivered' | 'failed'

interface Customer {
  id: string
  telegram_id: number | null
  full_name: string
  telegram_username: string | null
  phone: string | null
  is_blocked: boolean
}

interface OrderItem {
  id: string
  product_id: string | null
  product_name: string
  unit_price: string
  quantity: number
  fulfillment_status: FulfillmentStatus
  customer_input: Record<string, unknown> | null
  is_gift: boolean
  recipient_snapshot: Record<string, unknown> | null
}

interface AdminIdentity {
  id: string
  full_name: string
  email: string
  role: string
}

interface LatestPayment {
  method: string
  status: string
  amount: string
  currency: string
  created_at: string
}

interface Payment {
  id: string
  order_id: string
  method: string
  status: string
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

interface Order {
  id: string
  order_number: string
  customer_id: string
  status: OrderStatus
  subtotal_amount: string
  discount_amount: string
  total_amount: string
  currency: string
  notes: string | null
  expires_at: string
  created_at: string
  items: OrderItem[]
}

interface OrderListItem extends Order {
  customer: Customer
  latest_payment: LatestPayment | null
  assigned_admin: AdminIdentity | null
}

interface AppliedReward {
  campaign_id: string
  campaign_name: string
  campaign_type: string
  reward_type: string
  reward_value: string
  currency: string
  claim_status: string
  reserved_cost: string
  actual_cost: string
}

interface OrderDetail extends OrderListItem {
  payments: Payment[]
  applied_reward: AppliedReward | null
}

interface OrderPage {
  items: OrderListItem[]
  total: number
  limit: number
  offset: number
}

const PAGE_SIZE = 20

const statuses: OrderStatus[] = [
  'pending_payment',
  'payment_submitted',
  'paid',
  'processing',
  'completed',
  'cancelled',
  'expired',
  'refunded',
]

const allowedTransitions: Record<OrderStatus, OrderStatus[]> = {
  pending_payment: ['cancelled'],
  payment_submitted: ['cancelled'],
  paid: ['processing', 'completed', 'refunded'],
  processing: ['completed', 'refunded'],
  completed: ['refunded'],
  cancelled: [],
  expired: ['cancelled'],
  refunded: [],
}

const statusStyles: Record<OrderStatus, string> = {
  pending_payment: 'bg-amber-50 text-amber-700 ring-amber-200',
  payment_submitted: 'bg-blue-50 text-blue-700 ring-blue-200',
  paid: 'bg-green-50 text-green-700 ring-green-200',
  processing: 'bg-indigo-50 text-indigo-700 ring-indigo-200',
  completed: 'bg-emerald-50 text-emerald-700 ring-emerald-200',
  cancelled: 'bg-red-50 text-red-700 ring-red-200',
  expired: 'bg-slate-100 text-slate-600 ring-slate-200',
  refunded: 'bg-purple-50 text-purple-700 ring-purple-200',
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

function StatusBadge({ status }: { status: OrderStatus }) {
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

export default function OrdersPage() {
  const { token, admin } = useAuth()
  const [orders, setOrders] = useState<OrderPage | null>(null)
  const [status, setStatus] = useState<'all' | OrderStatus>('all')
  const [search, setSearch] = useState('')
  const [debouncedSearch, setDebouncedSearch] = useState('')
  const [page, setPage] = useState(1)
  const [reloadKey, setReloadKey] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [selected, setSelected] = useState<OrderDetail | null>(null)
  const [detailLoading, setDetailLoading] = useState(false)
  const [detailError, setDetailError] = useState('')
  const [updatingStatus, setUpdatingStatus] = useState(false)
  const [updatingItemId, setUpdatingItemId] = useState<string | null>(null)
  const [refundDialogOpen, setRefundDialogOpen] = useState(false)

  useEffect(() => {
    if (!refundDialogOpen) return

    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape' && !updatingStatus) {
        setRefundDialogOpen(false)
      }
    }

    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [refundDialogOpen, updatingStatus])

  const canManageOrders = admin?.role === 'super_admin'
    || admin?.role === 'admin'
    || admin?.role === 'support'

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedSearch(search.trim())
      setPage(1)
    }, 300)
    return () => window.clearTimeout(timer)
  }, [search])

  useEffect(() => {
    let active = true

    async function loadOrders() {
      if (!token) {
        setLoading(false)
        setError('Your session is unavailable. Please log in again.')
        return
      }

      setLoading(true)
      setError('')

      const params = new URLSearchParams({
        limit: String(PAGE_SIZE),
        offset: String((page - 1) * PAGE_SIZE),
      })
      if (status !== 'all') params.set('status', status)
      if (debouncedSearch) params.set('search', debouncedSearch)

      try {
        const result = await apiRequest<OrderPage>(
          `/admin/orders?${params.toString()}`,
          {},
          token,
        )
        if (active) setOrders(result)
      } catch (err) {
        if (active) {
          setError(err instanceof Error ? err.message : 'Unable to load orders.')
        }
      } finally {
        if (active) setLoading(false)
      }
    }

    void loadOrders()
    return () => {
      active = false
    }
  }, [token, status, debouncedSearch, page, reloadKey])

  const pageCount = Math.max(1, Math.ceil((orders?.total ?? 0) / PAGE_SIZE))
  const rangeLabel = useMemo(() => {
    if (!orders || orders.total === 0) return 'Showing 0 orders'
    const first = orders.offset + 1
    const last = Math.min(orders.offset + orders.items.length, orders.total)
    return `Showing ${first}–${last} of ${orders.total} orders`
  }, [orders])

  async function updateItemFulfillment(
    itemId: string,
    nextStatus: FulfillmentStatus,
  ) {
    if (!token || !selected || updatingItemId || !canManageOrders) return

    setUpdatingItemId(itemId)
    setDetailError('')

    try {
      const updatedItem = await apiRequest<OrderItem>(
        `/admin/orders/${encodeURIComponent(selected.order_number)}/items/${encodeURIComponent(itemId)}/fulfillment`,
        {
          method: 'POST',
          body: JSON.stringify({ status: nextStatus }),
        },
        token,
      )

      setSelected((current) => current
        ? {
            ...current,
            items: current.items.map((item) =>
              item.id === updatedItem.id ? { ...item, ...updatedItem } : item,
            ),
          }
        : current)
    } catch (err) {
      setDetailError(
        err instanceof Error ? err.message : 'Unable to update item fulfillment.',
      )
    } finally {
      setUpdatingItemId(null)
    }
  }

  async function openDetails(orderNumber: string) {
    if (!token) return
    setSelected(null)
    setDetailError('')
    setDetailLoading(true)

    try {
      const result = await apiRequest<OrderDetail>(
        `/admin/orders/${encodeURIComponent(orderNumber)}`,
        {},
        token,
      )
      setSelected(result)
    } catch (err) {
      setDetailError(err instanceof Error ? err.message : 'Unable to load order details.')
    } finally {
      setDetailLoading(false)
    }
  }

  async function updateStatus(nextStatus: OrderStatus) {
    if (!token || !selected || updatingStatus) return

    setUpdatingStatus(true)
    setDetailError('')

    try {
      const updated = await apiRequest<Order>(
        `/admin/orders/${encodeURIComponent(selected.order_number)}/status`,
        {
          method: 'POST',
          body: JSON.stringify({ status: nextStatus }),
        },
        token,
      )

      setSelected((current) => current ? { ...current, ...updated } : current)
      setReloadKey((value) => value + 1)
      if (nextStatus === 'refunded') setRefundDialogOpen(false)
    } catch (err) {
      setDetailError(err instanceof Error ? err.message : 'Unable to update order status.')
    } finally {
      setUpdatingStatus(false)
    }
  }

  function changeStatusFilter(value: string) {
    setStatus(value as 'all' | OrderStatus)
    setPage(1)
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-end">
        <div>
          <p className="text-xs font-bold tracking-widest text-slate-400">WORKSPACE</p>
          <h2 className="mt-2 text-2xl font-bold text-brand-dark">Orders</h2>
          <p className="mt-1 text-sm text-slate-500">
            Search, review and manage customer orders.
          </p>
        </div>
        <div className="text-xs text-slate-400">
          {admin?.role === 'admin'
            ? 'Showing orders assigned to your Telegram account'
            : 'Showing orders available to your role'}
        </div>
      </div>

      <div className="grid gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm md:grid-cols-[minmax(0,1fr)_220px]">
        <label className="block">
          <span className="mb-1.5 block text-xs font-semibold text-slate-500">Search orders</span>
          <input
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Order number, customer, username, phone or Telegram ID"
            className="w-full rounded-lg border border-slate-300 px-3 py-2.5 text-sm outline-none transition focus:border-brand focus:ring-2 focus:ring-brand/10"
          />
        </label>
        <label className="block">
          <span className="mb-1.5 block text-xs font-semibold text-slate-500">Order status</span>
          <select
            value={status}
            onChange={(event) => changeStatusFilter(event.target.value)}
            className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2.5 text-sm text-slate-700 outline-none focus:border-brand focus:ring-2 focus:ring-brand/10"
          >
            <option value="all">All statuses</option>
            {statuses.map((item) => (
              <option key={item} value={item}>{label(item)}</option>
            ))}
          </select>
        </label>
      </div>

      {error && (
        <div className="rounded-xl border border-red-200 bg-red-50 p-4">
          <p className="text-sm font-semibold text-red-700">Orders could not be loaded</p>
          <p className="mt-1 text-sm text-red-600">{error}</p>
          <button
            onClick={() => setReloadKey((value) => value + 1)}
            className="mt-3 rounded-lg bg-red-700 px-3 py-2 text-xs font-semibold text-white hover:bg-red-800"
          >
            Try again
          </button>
        </div>
      )}

      <section className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
        <div className="flex flex-col justify-between gap-2 border-b border-slate-100 px-5 py-4 sm:flex-row sm:items-center">
          <div>
            <h3 className="font-bold text-brand-dark">Order list</h3>
            <p className="mt-1 text-xs text-slate-400">{rangeLabel}</p>
          </div>
          <button
            onClick={() => setReloadKey((value) => value + 1)}
            disabled={loading}
            className="self-start rounded-lg border border-slate-200 px-3 py-2 text-xs font-semibold text-slate-600 hover:bg-slate-50 disabled:opacity-50 sm:self-auto"
          >
            Refresh
          </button>
        </div>

        {loading ? (
          <div className="p-12 text-center text-sm text-slate-500">Loading orders...</div>
        ) : !error && orders?.items.length === 0 ? (
          <div className="p-12 text-center">
            <p className="font-semibold text-slate-700">No orders found</p>
            <p className="mt-1 text-sm text-slate-400">Try changing the search term or status filter.</p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[1050px] border-collapse text-left">
              <thead className="bg-slate-50 text-[11px] uppercase tracking-wide text-slate-500">
                <tr>
                  <th className="px-5 py-3 font-semibold">Order / Customer</th>
                  <th className="px-4 py-3 font-semibold">Items</th>
                  <th className="px-4 py-3 font-semibold">Amount</th>
                  <th className="px-4 py-3 font-semibold">Status</th>
                  <th className="px-4 py-3 font-semibold">Latest payment</th>
                  <th className="px-4 py-3 font-semibold">Assigned admin</th>
                  <th className="px-4 py-3 font-semibold">Created</th>
                  <th className="px-5 py-3 text-right font-semibold">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {orders?.items.map((order) => (
                  <tr key={order.id} className="transition hover:bg-slate-50/70">
                    <td className="px-5 py-4">
                      <p className="text-sm font-bold text-brand">{order.order_number}</p>
                      <p className="mt-1 text-sm font-medium text-slate-700">{order.customer.full_name}</p>
                      <p className="mt-0.5 text-xs text-slate-400">
                        {order.customer.telegram_username
                          ? `@${order.customer.telegram_username}`
                          : order.customer.telegram_id
                            ? `Telegram ID: ${order.customer.telegram_id}`
                            : order.customer.phone || 'No Telegram details'}
                      </p>
                      {order.customer.is_blocked && (
                        <span className="mt-1 inline-block rounded bg-red-50 px-1.5 py-0.5 text-[10px] font-semibold text-red-600">Blocked customer</span>
                      )}
                    </td>
                    <td className="px-4 py-4">
                      <p className="max-w-48 truncate text-sm text-slate-700">
                        {order.items.map((item) => item.product_name).join(', ')}
                      </p>
                      <p className="mt-1 text-xs text-slate-400">
                        {order.items.reduce((sum, item) => sum + item.quantity, 0)} unit(s)
                      </p>
                    </td>
                    <td className="whitespace-nowrap px-4 py-4 text-sm font-semibold text-slate-700">
                      {money(order.total_amount, order.currency)}
                    </td>
                    <td className="px-4 py-4"><StatusBadge status={order.status} /></td>
                    <td className="px-4 py-4">
                      {order.latest_payment ? (
                        <>
                          <p className="text-xs font-semibold text-slate-700">{label(order.latest_payment.status)}</p>
                          <p className="mt-1 text-xs text-slate-400">{label(order.latest_payment.method)}</p>
                        </>
                      ) : <span className="text-xs text-slate-400">No payment</span>}
                    </td>
                    <td className="px-4 py-4 text-xs text-slate-600">
                      {order.assigned_admin?.full_name ?? 'Unassigned'}
                    </td>
                    <td className="whitespace-nowrap px-4 py-4 text-xs text-slate-500">
                      {dateTime(order.created_at)}
                    </td>
                    <td className="px-5 py-4 text-right">
                      <button
                        onClick={() => void openDetails(order.order_number)}
                        className="rounded-lg border border-slate-200 px-3 py-2 text-xs font-semibold text-brand hover:border-brand hover:bg-blue-50"
                      >
                        View details
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        <div className="flex flex-col justify-between gap-3 border-t border-slate-100 px-5 py-4 sm:flex-row sm:items-center">
          <p className="text-xs text-slate-500">{rangeLabel}</p>
          <div className="flex items-center gap-2">
            <button
              disabled={page <= 1 || loading}
              onClick={() => setPage((value) => Math.max(1, value - 1))}
              className="rounded-lg border border-slate-200 px-3 py-2 text-xs font-semibold text-slate-600 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-40"
            >
              Previous
            </button>
            <span className="px-2 text-xs text-slate-500">Page {page} of {pageCount}</span>
            <button
              disabled={page >= pageCount || loading}
              onClick={() => setPage((value) => Math.min(pageCount, value + 1))}
              className="rounded-lg border border-slate-200 px-3 py-2 text-xs font-semibold text-slate-600 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-40"
            >
              Next
            </button>
          </div>
        </div>
      </section>

      {(detailLoading || detailError || selected) && (
        <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-slate-950/50 p-3 backdrop-blur-[2px] sm:p-6">
          <div className="my-4 w-full max-w-4xl overflow-hidden rounded-2xl bg-surface shadow-2xl">
            <div className="flex items-start justify-between border-b border-slate-200 bg-white px-5 py-4 sm:px-6">
              <div>
                <p className="text-[10px] font-bold tracking-widest text-slate-400">ORDER DETAILS</p>
                <h3 className="mt-1 text-lg font-bold text-brand-dark">
                  {selected?.order_number ?? (detailLoading ? 'Loading order...' : 'Unable to open order')}
                </h3>
              </div>
              <button
                onClick={() => { setSelected(null); setDetailError(''); setDetailLoading(false) }}
                className="rounded-lg px-3 py-1.5 text-sm font-semibold text-slate-500 hover:bg-slate-100 hover:text-slate-800"
                aria-label="Close order details"
              >
                Close
              </button>
            </div>

            {detailLoading ? (
              <div className="p-12 text-center text-sm text-slate-500">Loading order details...</div>
            ) : detailError && !selected ? (
              <div className="p-6">
                <p className="text-sm text-red-600">{detailError}</p>
              </div>
            ) : selected && (
              <div className="max-h-[calc(100vh-130px)] space-y-4 overflow-y-auto p-4 sm:p-6">
                {detailError && (
                  <div className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">
                    {detailError}
                  </div>
                )}

                <div className="grid gap-3 sm:grid-cols-3">
                  <div className="rounded-xl border border-slate-200 bg-white p-4">
                    <p className="text-xs text-slate-400">Order total</p>
                    <p className="mt-1 text-xl font-bold text-brand-dark">{money(selected.total_amount, selected.currency)}</p>
                  </div>
                  <div className="rounded-xl border border-slate-200 bg-white p-4">
                    <p className="text-xs text-slate-400">Current status</p>
                    <div className="mt-2"><StatusBadge status={selected.status} /></div>
                  </div>
                  <div className="rounded-xl border border-slate-200 bg-white p-4">
                    <p className="text-xs text-slate-400">Created</p>
                    <p className="mt-1 text-sm font-semibold text-slate-700">{dateTime(selected.created_at)}</p>
                  </div>
                </div>

                <Section title="Order pricing">
                  <dl className="space-y-2 text-sm">
                    <div className="flex items-center justify-between gap-4"><dt className="text-slate-500">Subtotal</dt><dd className="font-medium text-slate-700">{money(selected.subtotal_amount, selected.currency)}</dd></div>
                    <div className="flex items-center justify-between gap-4"><dt className="text-slate-500">Discount</dt><dd className="font-medium text-emerald-700">−{money(selected.discount_amount, selected.currency)}</dd></div>
                    <div className="flex items-center justify-between gap-4 border-t border-slate-100 pt-2"><dt className="font-bold text-slate-700">Final total</dt><dd className="font-bold text-brand-dark">{money(selected.total_amount, selected.currency)}</dd></div>
                  </dl>
                </Section>

                {selected.applied_reward && (
                  <Section title="Applied reward">
                    <p className="font-semibold text-slate-800">{selected.applied_reward.campaign_name}</p>
                    <dl className="mt-3 grid gap-x-4 gap-y-2 text-xs sm:grid-cols-2">
                      <div><dt className="text-slate-400">Campaign type</dt><dd className="mt-0.5 text-slate-700">{label(selected.applied_reward.campaign_type)}</dd></div>
                      <div><dt className="text-slate-400">Reward</dt><dd className="mt-0.5 text-slate-700">{label(selected.applied_reward.reward_type)} · {selected.applied_reward.reward_type === 'percentage' ? `${selected.applied_reward.reward_value}%` : money(selected.applied_reward.reward_value, selected.applied_reward.currency)}</dd></div>
                      <div><dt className="text-slate-400">Claim status</dt><dd className="mt-0.5 text-slate-700">{label(selected.applied_reward.claim_status)}</dd></div>
                      <div><dt className="text-slate-400">Reserved cost</dt><dd className="mt-0.5 text-slate-700">{money(selected.applied_reward.reserved_cost, selected.applied_reward.currency)}</dd></div>
                      <div><dt className="text-slate-400">Actual cost</dt><dd className="mt-0.5 text-slate-700">{money(selected.applied_reward.actual_cost, selected.applied_reward.currency)}</dd></div>
                    </dl>
                  </Section>
                )}

                <div className="grid gap-4 lg:grid-cols-2">
                  <Section title="Customer">
                    <p className="font-semibold text-slate-800">{selected.customer.full_name}</p>
                    <dl className="mt-3 grid grid-cols-[110px_1fr] gap-y-2 text-xs">
                      <dt className="text-slate-400">Telegram ID</dt><dd className="text-slate-700">{selected.customer.telegram_id ?? '—'}</dd>
                      <dt className="text-slate-400">Username</dt><dd className="text-slate-700">{selected.customer.telegram_username ? `@${selected.customer.telegram_username}` : '—'}</dd>
                      <dt className="text-slate-400">Phone</dt><dd className="text-slate-700">{selected.customer.phone ?? '—'}</dd>
                      <dt className="text-slate-400">Account</dt><dd className={selected.customer.is_blocked ? 'font-semibold text-red-600' : 'text-emerald-700'}>{selected.customer.is_blocked ? 'Blocked' : 'Active'}</dd>
                    </dl>
                  </Section>

                  <Section title="Assignment">
                    {selected.assigned_admin ? (
                      <>
                        <p className="font-semibold text-slate-800">{selected.assigned_admin.full_name}</p>
                        <p className="mt-1 text-xs text-slate-500">{selected.assigned_admin.email}</p>
                        <p className="mt-1 text-xs text-slate-400">{label(selected.assigned_admin.role)}</p>
                      </>
                    ) : <p className="text-sm text-slate-400">This order is not assigned to an admin.</p>}
                  </Section>
                </div>

                <Section title={`Items (${selected.items.length})`}>
                  <div className="divide-y divide-slate-100">
                    {selected.items.map((item) => (
                      <div key={item.id} className="flex flex-col justify-between gap-2 py-3 first:pt-0 sm:flex-row sm:items-start">
                        <div>
                          <p className="text-sm font-semibold text-slate-700">{item.product_name}</p>
                          <p className="mt-1 text-xs text-slate-400">{item.quantity} × {money(item.unit_price, selected.currency)}</p>
                          {item.is_gift && (
                            <div className="mt-2 rounded-lg border border-amber-200 bg-amber-50 p-3">
                              <p className="text-xs font-semibold text-amber-800">🎁 Gift recipient</p>
                              {item.recipient_snapshot && Object.keys(item.recipient_snapshot).length > 0 ? (
                                <dl className="mt-2 grid gap-x-4 gap-y-1 text-xs sm:grid-cols-2">
                                  {Object.entries(item.recipient_snapshot).map(([key, value]) => (
                                    <div key={key}>
                                      <dt className="text-amber-700">{label(key)}</dt>
                                      <dd className="break-all font-medium text-slate-700">{String(value ?? '—')}</dd>
                                    </div>
                                  ))}
                                </dl>
                              ) : (
                                <p className="mt-1 text-xs text-amber-700">Recipient details unavailable.</p>
                              )}
                            </div>
                          )}
                          {item.customer_input && Object.keys(item.customer_input).length > 0 && (
                            <div className="mt-2">
                              <p className="text-xs font-semibold text-slate-500">Product fulfillment details</p>
                              <pre className="mt-1 max-w-full overflow-x-auto rounded-lg bg-slate-50 p-2 text-[11px] text-slate-600">{JSON.stringify(item.customer_input, null, 2)}</pre>
                            </div>
                          )}
                          <div className="mt-3 flex flex-wrap items-center gap-2">
                            <span className="rounded-full bg-slate-100 px-2.5 py-1 text-[11px] font-semibold text-slate-600">
                              Item fulfillment: {label(item.fulfillment_status)}
                            </span>
                            {canManageOrders && (
                              <>
                                {(item.fulfillment_status === 'pending' || item.fulfillment_status === 'failed') && (
                                  <button
                                    type="button"
                                    disabled={updatingItemId !== null}
                                    onClick={() => void updateItemFulfillment(item.id, 'processing')}
                                    className="rounded-lg border border-indigo-200 bg-indigo-50 px-3 py-1.5 text-xs font-semibold text-indigo-700 hover:bg-indigo-100 disabled:cursor-wait disabled:opacity-50"
                                  >
                                    {updatingItemId === item.id
                                      ? 'Updating...'
                                      : item.fulfillment_status === 'failed'
                                        ? 'Retry processing'
                                        : 'Start processing'}
                                  </button>
                                )}
                                {item.fulfillment_status === 'processing' && (
                                  <button
                                    type="button"
                                    disabled={updatingItemId !== null}
                                    onClick={() => void updateItemFulfillment(item.id, 'delivered')}
                                    className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-1.5 text-xs font-semibold text-emerald-700 hover:bg-emerald-100 disabled:cursor-wait disabled:opacity-50"
                                  >
                                    Mark delivered
                                  </button>
                                )}
                                {(item.fulfillment_status === 'pending' || item.fulfillment_status === 'processing') && (
                                  <button
                                    type="button"
                                    disabled={updatingItemId !== null}
                                    onClick={() => void updateItemFulfillment(item.id, 'failed')}
                                    className="rounded-lg border border-red-200 bg-red-50 px-3 py-1.5 text-xs font-semibold text-red-700 hover:bg-red-100 disabled:cursor-wait disabled:opacity-50"
                                  >
                                    Mark failed
                                  </button>
                                )}
                              </>
                            )}
                          </div>
                        </div>
                        <p className="whitespace-nowrap text-sm font-semibold text-slate-700">
                          {money(String(Number(item.unit_price) * item.quantity), selected.currency)}
                        </p>
                      </div>
                    ))}
                  </div>
                </Section>

                <Section title={`Payment history (${selected.payments.length})`}>
                  {selected.payments.length === 0 ? (
                    <p className="text-sm text-slate-400">No payment claims recorded.</p>
                  ) : (
                    <div className="space-y-3">
                      {selected.payments.map((payment) => (
                        <article key={payment.id} className="rounded-lg border border-slate-100 p-3">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <div>
                              <p className="text-sm font-semibold text-slate-700">{label(payment.method)} · {money(payment.amount, payment.currency)}</p>
                              <p className="mt-1 text-xs text-slate-400">{dateTime(payment.created_at)}</p>
                            </div>
                            <span className="rounded-full bg-slate-100 px-2.5 py-1 text-[11px] font-semibold text-slate-600">{label(payment.status)}</span>
                          </div>
                          <dl className="mt-3 grid gap-x-4 gap-y-2 text-xs sm:grid-cols-2">
                            <div><dt className="text-slate-400">Claimed reference</dt><dd className="mt-0.5 break-all text-slate-700">{payment.claimed_reference ?? '—'}</dd></div>
                            <div><dt className="text-slate-400">Verification</dt><dd className="mt-0.5 text-slate-700">{payment.verification_method ? label(payment.verification_method) : '—'}</dd></div>
                            <div><dt className="text-slate-400">Payer</dt><dd className="mt-0.5 text-slate-700">{payment.payer_name ?? '—'}</dd></div>
                            <div><dt className="text-slate-400">Payer phone</dt><dd className="mt-0.5 text-slate-700">{payment.payer_phone ?? '—'}</dd></div>
                          </dl>
                          {payment.review_reason && <p className="mt-2 text-xs text-amber-700">Review reason: {payment.review_reason}</p>}
                          {payment.admin_note && <p className="mt-2 text-xs text-slate-600">Admin note: {payment.admin_note}</p>}
                          {payment.proof_url && (
                            <a href={payment.proof_url} target="_blank" rel="noreferrer" className="mt-3 inline-block text-xs font-semibold text-blue-700 underline">
                              Open payment proof
                            </a>
                          )}
                          {payment.verified_at && <p className="mt-2 text-[11px] text-emerald-700">Verified {dateTime(payment.verified_at)}</p>}
                        </article>
                      ))}
                    </div>
                  )}
                </Section>

                <Section title="Order notes and expiry">
                  <p className="whitespace-pre-wrap text-sm text-slate-700">{selected.notes || 'No order notes.'}</p>
                  <p className="mt-3 text-xs text-slate-400">Expires: {dateTime(selected.expires_at)}</p>
                </Section>

                {canManageOrders && allowedTransitions[selected.status].length > 0 && (
                  <Section title="Update order status">
                    <p className="mb-3 text-xs text-slate-500">
                      Available transitions for this order. Payment verification controls the transition to Paid.
                    </p>
                    <div className="flex flex-wrap gap-2">
                      {allowedTransitions[selected.status].map((nextStatus) => (
                        <button
                          key={nextStatus}
                          disabled={updatingStatus}
                          onClick={() => {
                            if (nextStatus === 'refunded') {
                              setRefundDialogOpen(true)
                            } else {
                              void updateStatus(nextStatus)
                            }
                          }}
                          className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:border-brand hover:bg-blue-50 disabled:cursor-wait disabled:opacity-50"
                        >
                          {updatingStatus ? 'Updating...' : `Move to ${label(nextStatus)}`}
                        </button>
                      ))}
                    </div>
                  </Section>
                )}
              </div>
            )}
          </div>
        </div>
      )}

      {refundDialogOpen && selected && (
        <div
          className="fixed inset-0 z-[60] flex items-center justify-center overflow-y-auto bg-slate-950/65 p-3 backdrop-blur-sm sm:p-6"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget && !updatingStatus) {
              setRefundDialogOpen(false)
            }
          }}
        >
          <section
            role="dialog"
            aria-modal="true"
            aria-labelledby="refund-dialog-title"
            aria-describedby="refund-dialog-description"
            className="my-auto w-full max-w-md overflow-hidden rounded-2xl border border-white/20 bg-white shadow-2xl"
          >
            <div className="border-b border-amber-100 bg-gradient-to-br from-amber-50 via-white to-white px-5 py-6 sm:px-7">
              <div className="flex items-start gap-4">
                <div className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl bg-amber-100 text-2xl text-amber-700 ring-1 ring-amber-200">
                  ↗
                </div>
                <div className="min-w-0 flex-1">
                  <p className="text-[10px] font-bold tracking-[0.18em] text-amber-700">
                    FINANCIAL ACTION
                  </p>
                  <h3 id="refund-dialog-title" className="mt-1 text-xl font-bold text-slate-900">
                    Confirm wallet refund
                  </h3>
                  <p className="mt-1 text-sm leading-5 text-slate-500">
                    Review the refund details before confirming this action.
                  </p>
                </div>
              </div>
            </div>

            <div className="space-y-5 px-5 py-5 sm:px-7 sm:py-6">
              <div className="rounded-xl border border-slate-200 bg-slate-50 p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-xs font-medium text-slate-500">Order number</span>
                  <span className="break-all text-sm font-bold text-slate-800">
                    {selected.order_number}
                  </span>
                </div>
                <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-slate-200 pt-3">
                  <span className="text-xs font-medium text-slate-500">Customer</span>
                  <span className="text-sm font-semibold text-slate-800">
                    {selected.customer.full_name}
                  </span>
                </div>
              </div>

              <div className="rounded-xl bg-emerald-50 px-4 py-5 text-center ring-1 ring-inset ring-emerald-100">
                <p className="text-xs font-semibold uppercase tracking-wider text-emerald-700">
                  Refund amount
                </p>
                <p className="mt-2 break-words text-3xl font-extrabold tracking-tight text-emerald-800 sm:text-4xl">
                  {money(selected.total_amount, selected.currency)}
                </p>
              </div>

              <div
                id="refund-dialog-description"
                className="rounded-xl border border-amber-200 bg-amber-50 p-4"
              >
                <div className="flex gap-3">
                  <span className="mt-0.5 text-lg text-amber-700" aria-hidden="true">ⓘ</span>
                  <div>
                    <p className="text-sm font-bold text-amber-900">
                      Refund goes to the customer's wallet
                    </p>
                    <p className="mt-1 text-xs leading-5 text-amber-800">
                      This credits the customer's Bro Code wallet. It does not return
                      money to the original payment method. The order will be marked
                      as refunded.
                    </p>
                  </div>
                </div>
              </div>

              <div className="flex flex-col-reverse gap-2 border-t border-slate-100 pt-4 sm:flex-row sm:justify-end">
                <button
                  type="button"
                  disabled={updatingStatus}
                  onClick={() => setRefundDialogOpen(false)}
                  className="inline-flex min-h-11 items-center justify-center rounded-xl border border-slate-300 bg-white px-5 py-2.5 text-sm font-semibold text-slate-700 transition hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  disabled={updatingStatus}
                  onClick={() => void updateStatus('refunded')}
                  className="inline-flex min-h-11 items-center justify-center gap-2 rounded-xl bg-emerald-700 px-5 py-2.5 text-sm font-bold text-white shadow-sm transition hover:bg-emerald-800 focus:outline-none focus:ring-4 focus:ring-emerald-200 disabled:cursor-wait disabled:opacity-60"
                >
                  {updatingStatus ? (
                    <>
                      <span className="h-4 w-4 animate-spin rounded-full border-2 border-white/40 border-t-white" />
                      Processing refund...
                    </>
                  ) : 'Confirm refund'}
                </button>
              </div>
            </div>
          </section>
        </div>
      )}
    </div>
  )
}
