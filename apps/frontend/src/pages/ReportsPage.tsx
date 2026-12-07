import { useEffect, useMemo, useState } from 'react'
import {
  Bar, BarChart, CartesianGrid, Cell, Legend, Line, LineChart, Pie,
  PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'
import { apiRequest } from '../api/client'
import { useAuth } from '../auth/useAuth'

type Period = 'day' | 'week' | 'month' | 'year' | 'custom'
interface TrendPoint { bucket: string; count: number }
interface CurrencyTotal { currency: string; count: number; amount: string }
interface WalletBalance {
  customer_id: string
  customer_name: string
  telegram_id: number | null
  currency: string
  balance: string
}
interface WalletTransaction {
  id: string
  customer_id: string
  customer_name: string
  telegram_id: number | null
  telegram_username: string | null
  transaction_type: string
  amount: string
  balance_after: string
  currency: string
  source_type: string
  source_id: string | null
  note: string | null
  created_by: string | null
  created_by_name: string | null
  created_at: string
}
interface CampaignReport {
  id: string
  name: string
  description: string | null
  campaign_type: string
  reward_type: string
  currency: string
  reward_value: string
  reward_cost: string
  reward_product_id: string | null
  reward_quantity: number
  minimum_paid_orders: number
  referrals_required: number
  max_claims: number | null
  max_winners: number | null
  is_active: boolean
  starts_at: string
  ends_at: string | null
  created_at: string
  budget_snapshot: {
    budget_limit: string
    reserved_budget: string
    spent_budget: string
    remaining_budget: string
  }
  claim_activity: Record<string, number>
  reward_transaction_activity: {
    transaction_type: string
    currency: string
    count: number
    gross_amount: string
  }[]
  referral_progress_snapshot?: {
    referrals_required: number
    total_referrals: number
    status_counts: Record<string, number>
    qualified_or_rewarded: number
  }
  milestone_progress_snapshot?: {
    customers_tracked: number
    allocation_statuses: Record<string, number>
  }
}
interface PageResult<T> {
  items: T[]
  total: number
  limit: number
  offset: number
}
interface Report {
  timezone: string
  period: Period
  start_date: string
  end_date: string
  generated_at: string
  summary: { orders: number; total_customers: number; new_customers: number }
  order_statuses: Record<string, number>
  trends: { granularity: 'hour' | 'day' | 'month'; orders: TrendPoint[]; new_customers: TrendPoint[] }
  top_products: { product_name: string; units_sold: number; order_count: number }[]
  financial: null | {
    verified_payment_count: number
    pending_payment_reviews: number
    matched_bank_receipts: { currency: string; amount: string }[]
    receipt_trend: { bucket: string; currency: string; amount: string }[]
    payment_methods: { method: string; count: number }[]
    manual_overrides: { currency: string; count: number; approved_expected_amount: string }[]
    wallet: {
      total_wallet_customers: number
      customers_with_positive_balance: number
      liability_by_currency: {
        currency: string
        total_balance: string
        account_count: number
      }[]
      verified_deposits: {
        count: number
        totals_by_currency: CurrencyTotal[]
        payment_methods: {
          method: string
          currency: string
          count: number
          amount: string
        }[]
      }
    }
    receiving_accounts: {
      account_id: string
      label: string
      method: string
      matched_transaction_count: number
      totals_by_currency: CurrencyTotal[]
      funding_breakdown: {
        order_payments: CurrencyTotal[]
        wallet_deposits: CurrencyTotal[]
      }
    }[]
  }
}

const statusColors: Record<string, string> = {
  paid: '#16a34a', completed: '#059669', pending_payment: '#f59e0b',
  payment_submitted: '#3b82f6', processing: '#6366f1', cancelled: '#ef4444',
  expired: '#94a3b8', refunded: '#a855f7',
}
const palette = ['#2563eb', '#0d9488', '#f59e0b', '#8b5cf6', '#ec4899']
const number = (n: number) => new Intl.NumberFormat('en').format(n)
const money = (n: string, currency: string) =>
  `${new Intl.NumberFormat('en', { maximumFractionDigits: 2 }).format(Number(n))} ${currency}`
const title = (s: string) => s.replaceAll('_', ' ').replace(/\b\w/g, c => c.toUpperCase())
const bucketLabel = (s: string, granularity: Report['trends']['granularity']) => {
  const d = new Date(s)
  const options: Intl.DateTimeFormatOptions = granularity === 'hour'
    ? { hour: 'numeric', timeZone: 'Africa/Addis_Ababa' }
    : granularity === 'month'
      ? { month: 'short', year: '2-digit', timeZone: 'Africa/Addis_Ababa' }
      : { day: 'numeric', month: 'short', timeZone: 'Africa/Addis_Ababa' }
  return new Intl.DateTimeFormat('en', options).format(d)
}
const dateLabel = (s: string | null | undefined) => {
  if (!s) return '—'
  const dateValue = /^\d{4}-\d{2}-\d{2}$/.test(s)
    ? `${s}T12:00:00+03:00`
    : s
  const date = new Date(dateValue)
  if (!Number.isFinite(date.getTime())) return '—'
  return new Intl.DateTimeFormat('en', {
    dateStyle: 'medium', timeZone: 'Africa/Addis_Ababa',
  }).format(date)
}

function Panel({ title: heading, subtitle, children }: {
  title: string; subtitle?: string; children: React.ReactNode
}) {
  return <section className="min-w-0 rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
    <div className="mb-5"><h3 className="font-bold text-brand-dark">{heading}</h3>
      {subtitle && <p className="mt-1 text-xs text-slate-400">{subtitle}</p>}</div>
    {children}
  </section>
}
function Metric({ label, value, detail, accent }: {
  label: string; value: string; detail: string; accent: string
}) {
  return <article className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
    <div className={`mb-4 h-1 w-10 rounded-full ${accent}`} />
    <p className="text-sm font-medium text-slate-500">{label}</p>
    <p className="mt-2 text-3xl font-bold tracking-tight text-brand-dark">{value}</p>
    <p className="mt-2 text-xs text-slate-400">{detail}</p>
  </article>
}

type ReportTab = 'overview' | 'wallet' | 'reconciliation' | 'campaigns'

export default function ReportsPage() {
  const { admin, token } = useAuth()
  const canViewRestrictedReports = admin?.role === 'admin' || admin?.role === 'super_admin'
  const [activeTab, setActiveTab] = useState<ReportTab>('overview')
  const [period, setPeriod] = useState<Period>('month')
  const [walletBalances, setWalletBalances] = useState<PageResult<WalletBalance> | null>(null)
  const [walletTransactions, setWalletTransactions] = useState<PageResult<WalletTransaction> | null>(null)
  const [campaignReports, setCampaignReports] = useState<PageResult<CampaignReport> | null>(null)
  const [walletLoading, setWalletLoading] = useState(false)
  const [campaignLoading, setCampaignLoading] = useState(false)
  const [walletError, setWalletError] = useState('')
  const [campaignError, setCampaignError] = useState('')
  const [balanceSearch, setBalanceSearch] = useState('')
  const [balanceCurrency, setBalanceCurrency] = useState('')
  const [balanceOffset, setBalanceOffset] = useState(0)
  const [transactionSearch, setTransactionSearch] = useState('')
  const [transactionType, setTransactionType] = useState('')
  const [transactionCurrency, setTransactionCurrency] = useState('')
  const [transactionOffset, setTransactionOffset] = useState(0)
  const [campaignSearch, setCampaignSearch] = useState('')
  const [campaignType, setCampaignType] = useState('')
  const [campaignCurrency, setCampaignCurrency] = useState('')
  const [campaignOffset, setCampaignOffset] = useState(0)
  const [startDate, setStartDate] = useState('')
  const [endDate, setEndDate] = useState('')
  const [data, setData] = useState<Report | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const reportStartDate = data?.start_date.slice(0, 10) ?? ''
  const reportEndDate = data?.end_date.slice(0, 10) ?? ''

  useEffect(() => {
    let active = true
    async function load() {
      if (!token) {
        setLoading(false)
        setError('Your session is unavailable. Please log in again.')
        return
      }
      if (period === 'custom' && (!startDate || !endDate || startDate > endDate)) {
        setLoading(false)
        setError(startDate && endDate
          ? 'Start date cannot be after end date.'
          : 'Choose both dates to generate a custom report.')
        return
      }
      setLoading(true)
      setError('')
      const params = new URLSearchParams({ period })
      if (period === 'custom') {
        params.set('start_date', startDate)
        params.set('end_date', endDate)
      }
      try {
        const result = await apiRequest<Report>(`/admin/reports?${params}`, {}, token)
        if (active) setData(result)
      } catch (e) {
        if (active) setError(e instanceof Error ? e.message : 'Unable to load report data.')
      } finally {
        if (active) setLoading(false)
      }
    }
    void load()
    return () => { active = false }
  }, [token, period, startDate, endDate])

  useEffect(() => {
    if (!canViewRestrictedReports || activeTab !== 'wallet' || !token || !reportStartDate || !reportEndDate) return
    let active = true

    async function loadWalletReports() {
      setWalletLoading(true)
      setWalletError('')
      const balanceParams = new URLSearchParams({ limit: '25', offset: String(balanceOffset) })
      if (balanceSearch.trim()) balanceParams.set('search', balanceSearch.trim())
      if (balanceCurrency) balanceParams.set('currency', balanceCurrency)

      const transactionParams = new URLSearchParams({
        limit: '25',
        offset: String(transactionOffset),
        start_date: reportStartDate,
        end_date: reportEndDate,
      })
      if (transactionSearch.trim()) transactionParams.set('search', transactionSearch.trim())
      if (transactionType) transactionParams.set('transaction_type', transactionType)
      if (transactionCurrency) transactionParams.set('currency', transactionCurrency)

      try {
        const [balances, transactions] = await Promise.all([
          apiRequest<PageResult<WalletBalance>>(
            `/admin/reports/wallet-balances?${balanceParams}`, {}, token ?? undefined,
          ),
          apiRequest<PageResult<WalletTransaction>>(
            `/admin/reports/wallet-transactions?${transactionParams}`, {}, token ?? undefined,
          ),
        ])
        if (active) {
          setWalletBalances(balances)
          setWalletTransactions(transactions)
        }
      } catch (e) {
        if (active) setWalletError(e instanceof Error ? e.message : 'Unable to load wallet reports.')
      } finally {
        if (active) setWalletLoading(false)
      }
    }

    void loadWalletReports()
    return () => { active = false }
  }, [
    activeTab, canViewRestrictedReports, token, reportStartDate, reportEndDate,
    balanceSearch, balanceCurrency, balanceOffset, transactionSearch,
    transactionType, transactionCurrency, transactionOffset,
  ])

  useEffect(() => {
    if (!canViewRestrictedReports || activeTab !== 'campaigns' || !token || !reportStartDate || !reportEndDate) return
    let active = true

    async function loadCampaignReports() {
      setCampaignLoading(true)
      setCampaignError('')
      const params = new URLSearchParams({
        limit: '25',
        offset: String(campaignOffset),
        start_date: reportStartDate,
        end_date: reportEndDate,
      })
      if (campaignSearch.trim()) params.set('search', campaignSearch.trim())
      if (campaignType) params.set('campaign_type', campaignType)
      if (campaignCurrency) params.set('currency', campaignCurrency)

      try {
        const result = await apiRequest<PageResult<CampaignReport>>(
          `/admin/reports/campaigns?${params}`, {}, token ?? undefined,
        )
        if (active) setCampaignReports(result)
      } catch (e) {
        if (active) setCampaignError(e instanceof Error ? e.message : 'Unable to load campaign reports.')
      } finally {
        if (active) setCampaignLoading(false)
      }
    }

    void loadCampaignReports()
    return () => { active = false }
  }, [
    activeTab, canViewRestrictedReports, token, reportStartDate, reportEndDate,
    campaignSearch, campaignType, campaignCurrency, campaignOffset,
  ])

  const statuses = useMemo(() => Object.entries(data?.order_statuses ?? {})
    .map(([name, value]) => ({ name: title(name), value, color: statusColors[name] ?? '#64748b' }))
    .sort((a, b) => b.value - a.value), [data])

  const trends = useMemo(() => (data?.trends.orders ?? []).map(point => ({
    label: bucketLabel(point.bucket, data?.trends.granularity ?? 'day'),
    orders: point.count,
    customers: data?.trends.new_customers.find(x => x.bucket === point.bucket)?.count ?? 0,
  })), [data])

  const receipts = useMemo(() => {
    const rows = data?.financial?.receipt_trend ?? []
    const currencies = [...new Set(rows.map(x => x.currency))]
    const buckets = [...new Set(rows.map(x => x.bucket))]
    return {
      currencies,
      rows: buckets.map(bucket => {
        const point: Record<string, string | number> = {
          bucket: bucketLabel(bucket, data?.trends.granularity ?? 'day'),
        }
        currencies.forEach(currency => {
          point[currency] = Number(rows.find(x => x.bucket === bucket && x.currency === currency)?.amount ?? 0)
        })
        return point
      }),
    }
  }, [data])

  return <div className="space-y-7">
    <div className="flex flex-col justify-between gap-4 lg:flex-row lg:items-end">
      <div>
        <p className="text-xs font-bold tracking-widest text-slate-400">ANALYTICS</p>
        <h2 className="mt-2 text-2xl font-bold text-brand-dark">Reports</h2>
        <p className="mt-1 text-sm text-slate-500">Track orders, customer activity, products, and payment performance.</p>
        {data && <p className="mt-2 text-xs text-slate-400">{dateLabel(data.start_date)} – {dateLabel(data.end_date)} · {data.timezone}</p>}
      </div>
      <div className="flex flex-col gap-2 sm:flex-row sm:items-end">
        <label className="text-xs font-semibold text-slate-500">Reporting period
          <select value={period} onChange={e => setPeriod(e.target.value as Period)}
            className="mt-1 block min-w-40 rounded-lg border border-slate-300 bg-white px-3 py-2.5 text-sm text-slate-700">
            <option value="day">Today</option><option value="week">This week</option>
            <option value="month">This month</option><option value="year">This year</option>
            <option value="custom">Custom range</option>
          </select>
        </label>
        {period === 'custom' && <>
          <label className="text-xs font-semibold text-slate-500">Start date
            <input type="date" value={startDate} onChange={e => setStartDate(e.target.value)}
              className="mt-1 block rounded-lg border border-slate-300 px-3 py-2 text-sm" />
          </label>
          <label className="text-xs font-semibold text-slate-500">End date
            <input type="date" value={endDate} min={startDate || undefined} onChange={e => setEndDate(e.target.value)}
              className="mt-1 block rounded-lg border border-slate-300 px-3 py-2 text-sm" />
          </label>
        </>}
      </div>
    </div>

    <nav aria-label="Report sections" className="flex flex-wrap gap-2 border-b border-slate-200 pb-3">
      {([
        ['overview', 'Overview'],
        ...(canViewRestrictedReports ? [
          ['wallet', 'Wallet'],
          ['reconciliation', 'Reconciliation'],
          ['campaigns', 'Campaigns'],
        ] : []),
      ] as [ReportTab, string][]).map(([tab, label]) => (
        <button key={tab} type="button" onClick={() => setActiveTab(tab)}
          aria-current={activeTab === tab ? 'page' : undefined}
          className={`rounded-lg px-4 py-2 text-sm font-semibold ${
            activeTab === tab
              ? 'bg-brand-dark text-white'
              : 'bg-slate-100 text-slate-600 hover:bg-slate-200'
          }`}>
          {label}
        </button>
      ))}
    </nav>

    {loading && <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">Loading report data...</div>}
    {error && <div className="rounded-xl border border-red-200 bg-red-50 p-5">
      <p className="text-sm font-semibold text-red-700">Report could not be loaded</p>
      <p className="mt-1 text-sm text-red-600">{error}</p></div>}

    {activeTab === 'overview' && data && !loading && !error && <>
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
        <Metric label="Orders" value={number(data.summary.orders)} detail="Created during this period" accent="bg-blue-600" />
        <Metric label="Customers with orders" value={number(data.summary.total_customers)} detail="Unique customers who ordered during this period" accent="bg-indigo-500" />
        <Metric label="New customers" value={number(data.summary.new_customers)} detail="Joined during this period and have orders" accent="bg-emerald-500" />
      </div>

      <div className="grid gap-6 xl:grid-cols-2">
        <Panel title="Order and customer trends" subtitle={`Activity grouped by ${data.trends.granularity}`}>
          {trends.length ? <div className="h-72 w-full"><ResponsiveContainer width="100%" height="100%">
            <LineChart data={trends} margin={{ top: 8, right: 12, left: -18, bottom: 4 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" /><XAxis dataKey="label" tick={{ fontSize: 11 }} minTickGap={18} />
              <YAxis allowDecimals={false} tick={{ fontSize: 11 }} /><Tooltip /><Legend />
              <Line type="monotone" dataKey="orders" name="Orders" stroke="#2563eb" strokeWidth={2.5} dot={false} />
              <Line type="monotone" dataKey="customers" name="New customers" stroke="#0d9488" strokeWidth={2.5} dot={false} />
            </LineChart></ResponsiveContainer></div> : <p className="py-12 text-center text-sm text-slate-400">No trend data for this period.</p>}
        </Panel>
        <Panel title="Order status breakdown" subtitle={`${number(statuses.reduce((sum, x) => sum + x.value, 0))} orders in this period`}>
          {statuses.length ? <div className="flex flex-col items-center gap-4 sm:flex-row">
            <div className="h-56 w-full sm:w-1/2"><ResponsiveContainer width="100%" height="100%">
              <PieChart><Pie data={statuses} dataKey="value" nameKey="name" innerRadius={55} outerRadius={88} paddingAngle={2}>
                {statuses.map(x => <Cell key={x.name} fill={x.color} />)}</Pie><Tooltip /></PieChart>
            </ResponsiveContainer></div>
            <div className="w-full space-y-3 sm:w-1/2">{statuses.map(x => <div key={x.name} className="flex items-center justify-between gap-3 text-sm">
              <span className="flex items-center gap-2 text-slate-600"><span className="size-2.5 rounded-full" style={{ backgroundColor: x.color }} />{x.name}</span>
              <strong className="text-brand-dark">{number(x.value)}</strong></div>)}</div>
          </div> : <p className="py-12 text-center text-sm text-slate-400">No orders in this period.</p>}
        </Panel>
      </div>

      <Panel title="Top products" subtitle="Units sold on paid, processing, and completed orders">
        {data.top_products.length ? <div className="h-80 w-full"><ResponsiveContainer width="100%" height="100%">
          <BarChart data={data.top_products} layout="vertical" margin={{ top: 4, right: 20, left: 12, bottom: 4 }}>
            <CartesianGrid strokeDasharray="3 3" horizontal={false} stroke="#e2e8f0" />
            <XAxis type="number" allowDecimals={false} tick={{ fontSize: 11 }} />
            <YAxis type="category" dataKey="product_name" width={125} tick={{ fontSize: 11 }} />
            <Tooltip /><Bar dataKey="units_sold" name="Units sold" fill="#2563eb" radius={[0, 5, 5, 0]} />
          </BarChart></ResponsiveContainer></div> : <p className="py-12 text-center text-sm text-slate-400">No qualifying product sales in this period.</p>}
        {data.top_products.length > 0 && <div className="mt-3 overflow-x-auto"><table className="w-full text-left text-xs">
          <thead className="text-slate-400"><tr><th className="py-2">Product</th><th className="py-2 text-right">Units</th><th className="py-2 text-right">Orders</th></tr></thead>
          <tbody>{data.top_products.map(p => <tr key={p.product_name} className="border-t border-slate-100">
            <td className="py-2.5 font-medium text-slate-700">{p.product_name}</td><td className="py-2.5 text-right">{number(p.units_sold)}</td><td className="py-2.5 text-right">{number(p.order_count)}</td>
          </tr>)}</tbody></table></div>}
      </Panel>

      {data.financial && <>
        <div className="flex items-center gap-2 border-t border-slate-200 pt-2">
          <h3 className="text-sm font-bold tracking-wide text-brand-dark">FINANCIAL REPORTS</h3>
          <span className="rounded-full bg-emerald-50 px-2.5 py-1 text-[10px] font-semibold text-emerald-700">Authorized</span>
        </div>
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <Metric label="Verified payments" value={number(data.financial.verified_payment_count)} detail="Verified during this period" accent="bg-emerald-500" />
          <Metric label="Pending reviews" value={number(data.financial.pending_payment_reviews)} detail="Awaiting payment review" accent="bg-amber-500" />
          <Metric label="Manual overrides" value={number(data.financial.manual_overrides.reduce((sum, x) => sum + x.count, 0))} detail="Manually approved payments" accent="bg-violet-500" />
          <Metric label="Receipt currencies" value={number(data.financial.matched_bank_receipts.length)} detail="Currencies with matched receipts" accent="bg-teal-500" />
        </div>
        <div className="grid gap-6 xl:grid-cols-2">
          <Panel title="Matched bank receipts" subtitle="Actual matched bank transaction amounts, grouped by currency">
            {data.financial.matched_bank_receipts.length ? <div className="space-y-3">
              {data.financial.matched_bank_receipts.map(x => <div key={x.currency} className="rounded-lg bg-emerald-50 p-4">
                <p className="text-xs font-medium text-emerald-700">{x.currency}</p>
                <p className="mt-1 text-2xl font-bold text-emerald-800">{money(x.amount, x.currency)}</p>
              </div>)}</div> : <p className="py-10 text-center text-sm text-slate-400">No matched receipts in this period.</p>}
          </Panel>
          <Panel title="Payment methods" subtitle="Verified payments grouped by payment method">
            {data.financial.payment_methods.length ? <div className="h-64 w-full"><ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.financial.payment_methods.map(x => ({ ...x, method: title(x.method) }))} margin={{ top: 8, right: 12, left: -18, bottom: 4 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" /><XAxis dataKey="method" tick={{ fontSize: 11 }} /><YAxis allowDecimals={false} tick={{ fontSize: 11 }} /><Tooltip />
                <Bar dataKey="count" name="Verified payments" radius={[5, 5, 0, 0]}>
                  {data.financial.payment_methods.map((x, i) => <Cell key={x.method} fill={palette[i % palette.length]} />)}
                </Bar>
              </BarChart></ResponsiveContainer></div> : <p className="py-10 text-center text-sm text-slate-400">No verified payments in this period.</p>}
          </Panel>
        </div>
        <Panel title="Receipt trend" subtitle="Actual matched receipts by transaction time. Different currencies are separate series and are never combined.">
          {receipts.rows.length ? <div className="h-72 w-full"><ResponsiveContainer width="100%" height="100%">
            <LineChart data={receipts.rows} margin={{ top: 8, right: 12, left: 4, bottom: 4 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" /><XAxis dataKey="bucket" tick={{ fontSize: 11 }} minTickGap={18} /><YAxis tick={{ fontSize: 11 }} /><Tooltip /><Legend />
              {receipts.currencies.map((c, i) => <Line key={c} type="monotone" dataKey={c} name={c} stroke={palette[i % palette.length]} strokeWidth={2.5} dot={false} />)}
            </LineChart></ResponsiveContainer></div> : <p className="py-10 text-center text-sm text-slate-400">No matched receipt trend for this period.</p>}
        </Panel>
        <Panel title="Manual payment overrides" subtitle="Approved expected payment amounts, not actual bank receipt totals">
          {data.financial.manual_overrides.length ? <div className="overflow-x-auto"><table className="w-full text-left text-sm">
            <thead className="text-xs text-slate-400"><tr><th className="pb-3">Currency</th><th className="pb-3 text-right">Overrides</th><th className="pb-3 text-right">Approved expected amount</th></tr></thead>
            <tbody>{data.financial.manual_overrides.map(x => <tr key={x.currency} className="border-t border-slate-100">
              <td className="py-3 font-semibold text-slate-700">{x.currency}</td><td className="py-3 text-right">{number(x.count)}</td>
              <td className="py-3 text-right font-semibold text-brand-dark">{money(x.approved_expected_amount, x.currency)}</td>
            </tr>)}</tbody></table></div> : <p className="py-8 text-center text-sm text-slate-400">No manual overrides in this period.</p>}
        </Panel>
      </>}
      <p className="text-right text-xs text-slate-400">Generated {new Intl.DateTimeFormat('en', {
        dateStyle: 'medium', timeStyle: 'short', timeZone: 'Africa/Addis_Ababa',
      }).format(new Date(data.generated_at))}</p>
    </>}

    {activeTab === 'wallet' && canViewRestrictedReports && data?.financial && <>
      {walletError && <div role="alert" className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-700">{walletError}</div>}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Metric label="Wallet customers" value={number(data.financial.wallet.total_wallet_customers)} detail="Customers with a wallet account" accent="bg-blue-600" />
        <Metric label="Positive balances" value={number(data.financial.wallet.customers_with_positive_balance)} detail="Accounts with a balance above zero" accent="bg-emerald-500" />
        <Metric label="Verified deposits" value={number(data.financial.wallet.verified_deposits.count)} detail="Verified during this period" accent="bg-teal-500" />
        <Metric label="Current liabilities" value={number(data.financial.wallet.liability_by_currency.length)} detail="Currencies with wallet balances; amounts shown separately below" accent="bg-violet-500" />
      </div>

      <Panel title="Current wallet liability" subtitle="Current outstanding wallet balances, not historical balances for the selected period. Currencies are kept separate.">
        {data.financial.wallet.liability_by_currency.length ? <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {data.financial.wallet.liability_by_currency.map(x => <div key={x.currency} className="rounded-lg bg-indigo-50 p-4">
            <p className="text-xs font-semibold text-indigo-700">{x.currency} · {number(x.account_count)} accounts</p>
            <p className="mt-1 text-2xl font-bold text-indigo-900">{money(x.total_balance, x.currency)}</p>
          </div>)}
        </div> : <p className="py-8 text-center text-sm text-slate-400">No wallet balances recorded.</p>}
      </Panel>

      <Panel title="Verified wallet deposits" subtitle="Deposits verified during the selected report period.">
        {data.financial.wallet.verified_deposits.totals_by_currency.length ? <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {data.financial.wallet.verified_deposits.totals_by_currency.map(x => <div key={x.currency} className="rounded-lg bg-emerald-50 p-4">
            <p className="text-xs font-semibold text-emerald-700">{x.currency} · {number(x.count)} deposits</p>
            <p className="mt-1 text-2xl font-bold text-emerald-900">{money(x.amount, x.currency)}</p>
          </div>)}
        </div> : <p className="py-6 text-center text-sm text-slate-400">No verified deposits in this period.</p>}
        {data.financial.wallet.verified_deposits.payment_methods.length > 0 && <div className="mt-4 overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="text-xs text-slate-400"><tr><th className="py-2">Method</th><th className="py-2">Currency</th><th className="py-2 text-right">Deposits</th><th className="py-2 text-right">Amount</th></tr></thead>
            <tbody>{data.financial.wallet.verified_deposits.payment_methods.map(x => <tr key={`${x.method}-${x.currency}`} className="border-t border-slate-100">
              <td className="py-3 font-medium text-slate-700">{title(x.method)}</td><td className="py-3">{x.currency}</td>
              <td className="py-3 text-right">{number(x.count)}</td><td className="py-3 text-right font-semibold">{money(x.amount, x.currency)}</td>
            </tr>)}</tbody>
          </table>
        </div>}
      </Panel>

      <Panel title="Current customer balances" subtitle="Search and filter the current wallet balance ledger.">
        <div className="mb-4 flex flex-col gap-3 sm:flex-row">
          <input aria-label="Search wallet customers" value={balanceSearch} onChange={e => { setBalanceSearch(e.target.value); setBalanceOffset(0) }} placeholder="Search customer or Telegram ID"
            className="min-w-0 flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm" />
          <input aria-label="Balance currency" value={balanceCurrency} onChange={e => { setBalanceCurrency(e.target.value.toUpperCase()); setBalanceOffset(0) }} placeholder="Currency (e.g. ETB)" maxLength={3}
            className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm sm:w-36" />
        </div>
        {walletLoading && <p className="py-5 text-center text-sm text-slate-500">Loading wallet reports...</p>}
        {!walletLoading && walletBalances && <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="text-xs text-slate-400"><tr><th className="pb-3">Customer</th><th className="pb-3">Telegram ID</th><th className="pb-3">Currency</th><th className="pb-3 text-right">Current balance</th></tr></thead>
            <tbody>{walletBalances.items.map(x => <tr key={`${x.customer_id}-${x.currency}`} className="border-t border-slate-100">
              <td className="py-3 font-medium text-slate-700">{x.customer_name}</td><td className="py-3">{x.telegram_id ?? '—'}</td>
              <td className="py-3">{x.currency}</td><td className="py-3 text-right font-semibold">{money(x.balance, x.currency)}</td>
            </tr>)}</tbody>
          </table>
          {!walletBalances.items.length && <p className="py-6 text-center text-sm text-slate-400">No matching wallet balances.</p>}
          <div className="mt-4 flex items-center justify-between text-xs text-slate-500">
            <span>{number(walletBalances.total)} accounts · Showing {walletBalances.total ? walletBalances.offset + 1 : 0}–{Math.min(walletBalances.offset + walletBalances.items.length, walletBalances.total)}</span>
            <div className="flex gap-2">
              <button type="button" disabled={walletBalances.offset === 0 || walletLoading} onClick={() => setBalanceOffset(Math.max(0, balanceOffset - 25))} className="rounded border px-3 py-1.5 disabled:opacity-40">Previous</button>
              <button type="button" disabled={walletBalances.offset + walletBalances.items.length >= walletBalances.total || walletLoading} onClick={() => setBalanceOffset(balanceOffset + 25)} className="rounded border px-3 py-1.5 disabled:opacity-40">Next</button>
            </div>
          </div>
        </div>}
      </Panel>

      <Panel title="Wallet ledger transactions" subtitle={`${dateLabel(data.start_date)} – ${dateLabel(data.end_date)} · Credits, debits, refunds, and adjustments.`}>
        <div className="mb-4 grid gap-3 sm:grid-cols-3">
          <input aria-label="Search wallet transactions" value={transactionSearch} onChange={e => { setTransactionSearch(e.target.value); setTransactionOffset(0) }} placeholder="Search customer, note, or ID"
            className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
          <select aria-label="Transaction type" value={transactionType} onChange={e => { setTransactionType(e.target.value); setTransactionOffset(0) }} className="rounded-lg border border-slate-300 px-3 py-2 text-sm">
            <option value="">All transaction types</option><option value="credit">Credit</option><option value="debit">Debit</option><option value="refund">Refund</option><option value="adjustment">Adjustment</option>
          </select>
          <input aria-label="Transaction currency" value={transactionCurrency} onChange={e => { setTransactionCurrency(e.target.value.toUpperCase()); setTransactionOffset(0) }} placeholder="Currency (e.g. ETB)" maxLength={3}
            className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
        </div>
        {walletLoading && <p className="py-5 text-center text-sm text-slate-500">Loading transactions...</p>}
        {!walletLoading && walletTransactions && <>
          <div className="overflow-x-auto"><table className="w-full text-left text-sm">
            <thead className="text-xs text-slate-400"><tr><th className="pb-3">Date</th><th className="pb-3">Customer</th><th className="pb-3">Type</th><th className="pb-3">Source</th><th className="pb-3">Currency</th><th className="pb-3 text-right">Amount</th><th className="pb-3 text-right">Balance after</th></tr></thead>
            <tbody>{walletTransactions.items.map(x => <tr key={x.id} className="border-t border-slate-100">
              <td className="py-3 whitespace-nowrap">{new Intl.DateTimeFormat('en', { dateStyle: 'medium', timeZone: 'Africa/Addis_Ababa' }).format(new Date(x.created_at))}</td>
              <td className="py-3">{x.customer_name}</td><td className="py-3">{title(x.transaction_type)}</td><td className="py-3">{title(x.source_type)}</td>
              <td className="py-3">{x.currency}</td><td className="py-3 text-right font-semibold">{money(x.amount, x.currency)}</td><td className="py-3 text-right">{money(x.balance_after, x.currency)}</td>
            </tr>)}</tbody>
          </table></div>
          {!walletTransactions.items.length && <p className="py-6 text-center text-sm text-slate-400">No wallet transactions in this period.</p>}
          <div className="mt-4 flex items-center justify-between text-xs text-slate-500">
            <span>{number(walletTransactions.total)} transactions</span>
            <div className="flex gap-2">
              <button type="button" disabled={walletTransactions.offset === 0 || walletLoading} onClick={() => setTransactionOffset(Math.max(0, transactionOffset - 25))} className="rounded border px-3 py-1.5 disabled:opacity-40">Previous</button>
              <button type="button" disabled={walletTransactions.offset + walletTransactions.items.length >= walletTransactions.total || walletLoading} onClick={() => setTransactionOffset(transactionOffset + 25)} className="rounded border px-3 py-1.5 disabled:opacity-40">Next</button>
            </div>
          </div>
        </>}
      </Panel>
    </>}

    {activeTab === 'reconciliation' && canViewRestrictedReports && data?.financial && <>
      <div className="rounded-xl border border-blue-100 bg-blue-50 p-4 text-sm text-blue-800">
        Matched bank transactions for {dateLabel(data.start_date)} – {dateLabel(data.end_date)}.
        Amounts are grouped by currency and separated by funding purpose.
      </div>

      {data.financial.receiving_accounts.length ? (
        <div className="space-y-5">
          {data.financial.receiving_accounts.map(account => (
            <Panel key={account.account_id} title={account.label} subtitle={`${title(account.method)} · ${number(account.matched_transaction_count)} matched transactions`}>
              <div className="mb-5">
                <h4 className="mb-3 text-xs font-bold uppercase tracking-wide text-slate-500">Matched totals</h4>
                {account.totals_by_currency.length ? (
                  <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
                    {account.totals_by_currency.map(total => (
                      <div key={total.currency} className="rounded-lg bg-emerald-50 p-4">
                        <p className="text-xs font-semibold text-emerald-700">{total.currency} · {number(total.count)} transactions</p>
                        <p className="mt-1 text-2xl font-bold text-emerald-900">{money(total.amount, total.currency)}</p>
                      </div>
                    ))}
                  </div>
                ) : <p className="text-sm text-slate-400">No matched totals for this account.</p>}
              </div>

              <div className="grid gap-5 md:grid-cols-2">
                <div>
                  <h4 className="mb-3 text-xs font-bold uppercase tracking-wide text-slate-500">Order payments</h4>
                  {account.funding_breakdown.order_payments.length ? (
                    <div className="space-y-2">
                      {account.funding_breakdown.order_payments.map(total => (
                        <div key={total.currency} className="flex items-center justify-between gap-3 rounded-lg bg-slate-50 p-3 text-sm">
                          <span className="font-medium text-slate-600">{total.currency} · {number(total.count)} transactions</span>
                          <strong className="text-brand-dark">{money(total.amount, total.currency)}</strong>
                        </div>
                      ))}
                    </div>
                  ) : <p className="text-sm text-slate-400">No matched order payments.</p>}
                </div>

                <div>
                  <h4 className="mb-3 text-xs font-bold uppercase tracking-wide text-slate-500">Wallet deposits</h4>
                  {account.funding_breakdown.wallet_deposits.length ? (
                    <div className="space-y-2">
                      {account.funding_breakdown.wallet_deposits.map(total => (
                        <div key={total.currency} className="flex items-center justify-between gap-3 rounded-lg bg-slate-50 p-3 text-sm">
                          <span className="font-medium text-slate-600">{total.currency} · {number(total.count)} transactions</span>
                          <strong className="text-brand-dark">{money(total.amount, total.currency)}</strong>
                        </div>
                      ))}
                    </div>
                  ) : <p className="text-sm text-slate-400">No matched wallet deposits.</p>}
                </div>
              </div>
            </Panel>
          ))}
        </div>
      ) : (
        <Panel title="Receiving-account reconciliation">
          <p className="py-10 text-center text-sm text-slate-400">No matched receiving-account transactions in this period.</p>
        </Panel>
      )}
    </>}

    {activeTab === 'campaigns' && canViewRestrictedReports && <>
      {campaignError && <div role="alert" className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-700">{campaignError}</div>}

      <Panel title="Campaign filters" subtitle={`${dateLabel(data?.start_date ?? '')} – ${dateLabel(data?.end_date ?? '')} · Campaigns overlapping this period`}>
        <div className="grid gap-3 sm:grid-cols-3">
          <input aria-label="Search campaigns" value={campaignSearch}
            onChange={e => { setCampaignSearch(e.target.value); setCampaignOffset(0) }}
            placeholder="Search campaign name"
            className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
          <select aria-label="Campaign type" value={campaignType}
            onChange={e => { setCampaignType(e.target.value); setCampaignOffset(0) }}
            className="rounded-lg border border-slate-300 px-3 py-2 text-sm">
            <option value="">All campaign types</option>
            <option value="discount">Discount</option>
            <option value="personal_gift">Personal gift</option>
            <option value="referral">Referral</option>
            <option value="milestone">Milestone</option>
          </select>
          <input aria-label="Campaign currency" value={campaignCurrency}
            onChange={e => { setCampaignCurrency(e.target.value.toUpperCase()); setCampaignOffset(0) }}
            placeholder="Currency (e.g. ETB)" maxLength={3}
            className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
        </div>
      </Panel>

      {campaignLoading && <p className="py-8 text-center text-sm text-slate-500">Loading campaign reports...</p>}

      {!campaignLoading && campaignReports && <>
        {campaignReports.items.length ? <div className="space-y-5">
          {campaignReports.items.map(campaign => (
            <Panel key={campaign.id} title={campaign.name}
              subtitle={`${title(campaign.campaign_type)} · ${campaign.is_active ? 'Active' : 'Inactive'} · ${campaign.currency}`}>
              {campaign.description && <p className="mb-4 text-sm text-slate-600">{campaign.description}</p>}

              <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
                <div className="rounded-lg bg-blue-50 p-3">
                  <p className="text-xs font-semibold text-blue-700">Reward</p>
                  <p className="mt-1 font-bold text-blue-900">{title(campaign.reward_type)}</p>
                  <p className="text-sm text-blue-800">
                    {campaign.reward_type === 'percentage'
                      ? `${campaign.reward_value}%`
                      : money(campaign.reward_value, campaign.currency)}
                  </p>
                </div>
                <div className="rounded-lg bg-slate-50 p-3">
                  <p className="text-xs font-semibold text-slate-500">Reward cost</p>
                  <p className="mt-1 font-bold text-slate-800">{money(campaign.reward_cost, campaign.currency)}</p>
                  <p className="text-xs text-slate-500">Per configured reward</p>
                </div>
                <div className="rounded-lg bg-slate-50 p-3">
                  <p className="text-xs font-semibold text-slate-500">Starts</p>
                  <p className="mt-1 font-bold text-slate-800">{dateLabel(campaign.starts_at)}</p>
                </div>
                <div className="rounded-lg bg-slate-50 p-3">
                  <p className="text-xs font-semibold text-slate-500">Ends</p>
                  <p className="mt-1 font-bold text-slate-800">{campaign.ends_at ? dateLabel(campaign.ends_at) : 'No end date'}</p>
                </div>
              </div>

              <div className="mt-5">
                <h4 className="mb-3 text-xs font-bold uppercase tracking-wide text-slate-500">
                  Budget snapshot · {campaign.currency}
                </h4>
                <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
                  {([
                    ['Budget limit', campaign.budget_snapshot.budget_limit],
                    ['Reserved', campaign.budget_snapshot.reserved_budget],
                    ['Spent', campaign.budget_snapshot.spent_budget],
                    ['Remaining', campaign.budget_snapshot.remaining_budget],
                  ] as [string, string][]).map(([label, amount]) => (
                    <div key={label} className="rounded-lg border border-slate-100 p-3">
                      <p className="text-xs text-slate-500">{label}</p>
                      <p className="mt-1 font-bold text-brand-dark">{money(amount, campaign.currency)}</p>
                    </div>
                  ))}
                </div>
              </div>

              <div className="mt-5 grid gap-5 md:grid-cols-2">
                <div>
                  <h4 className="mb-3 text-xs font-bold uppercase tracking-wide text-slate-500">
                    Claim activity · Selected period
                  </h4>
                  {Object.keys(campaign.claim_activity).length ? (
                    <div className="space-y-2">
                      {Object.entries(campaign.claim_activity).map(([status, count]) => (
                        <div key={status} className="flex items-center justify-between rounded-lg bg-slate-50 px-3 py-2 text-sm">
                          <span className="text-slate-600">{title(status)}</span>
                          <strong className="text-brand-dark">{number(count)}</strong>
                        </div>
                      ))}
                    </div>
                  ) : <p className="text-sm text-slate-400">No claims in this period.</p>}
                </div>

                <div>
                  <h4 className="mb-3 text-xs font-bold uppercase tracking-wide text-slate-500">
                    Reward transactions · Selected period
                  </h4>
                  {campaign.reward_transaction_activity.length ? (
                    <div className="space-y-2">
                      {campaign.reward_transaction_activity.map((item, index) => (
                        <div key={`${item.transaction_type}-${item.currency}-${index}`}
                          className="flex items-center justify-between gap-3 rounded-lg bg-slate-50 px-3 py-2 text-sm">
                          <div>
                            <p className="font-medium text-slate-700">{title(item.transaction_type)}</p>
                            <p className="text-xs text-slate-500">{number(item.count)} · {item.currency}</p>
                          </div>
                          <strong className="text-brand-dark">{money(item.gross_amount, item.currency)}</strong>
                        </div>
                      ))}
                    </div>
                  ) : <p className="text-sm text-slate-400">No reward transactions in this period.</p>}
                </div>
              </div>

              {campaign.referral_progress_snapshot && <div className="mt-5 rounded-xl border border-violet-100 p-4">
                <h4 className="text-xs font-bold uppercase tracking-wide text-violet-700">Referral progress · Current snapshot</h4>
                <div className="mt-3 grid gap-3 sm:grid-cols-3">
                  <Metric label="Total referrals" value={number(campaign.referral_progress_snapshot.total_referrals)} detail="Tracked for this campaign" accent="bg-violet-500" />
                  <Metric label="Required referrals" value={number(campaign.referral_progress_snapshot.referrals_required)} detail="Campaign qualification threshold" accent="bg-blue-500" />
                  <Metric label="Qualified or rewarded" value={number(campaign.referral_progress_snapshot.qualified_or_rewarded)} detail="Current qualifying progress" accent="bg-emerald-500" />
                </div>
                <div className="mt-4 space-y-2">
                  {Object.entries(campaign.referral_progress_snapshot.status_counts).map(([status, count]) => (
                    <div key={status} className="flex items-center justify-between rounded-lg bg-violet-50 px-3 py-2 text-sm">
                      <span className="text-violet-800">{title(status)}</span>
                      <strong className="text-violet-900">{number(count)}</strong>
                    </div>
                  ))}
                </div>
              </div>}

              {campaign.milestone_progress_snapshot && <div className="mt-5 rounded-xl border border-teal-100 p-4">
                <h4 className="text-xs font-bold uppercase tracking-wide text-teal-700">Milestone progress · Current snapshot</h4>
                <div className="mt-3">
                  <Metric label="Customers tracked" value={number(campaign.milestone_progress_snapshot.customers_tracked)} detail="Current campaign participants" accent="bg-teal-500" />
                </div>
                <div className="mt-4 space-y-2">
                  {Object.entries(campaign.milestone_progress_snapshot.allocation_statuses).map(([status, count]) => (
                    <div key={status} className="flex items-center justify-between rounded-lg bg-teal-50 px-3 py-2 text-sm">
                      <span className="text-teal-800">{title(status)}</span>
                      <strong className="text-teal-900">{number(count)}</strong>
                    </div>
                  ))}
                </div>
              </div>}
            </Panel>
          ))}
        </div> : <Panel title="Campaign reports">
          <p className="py-10 text-center text-sm text-slate-400">No campaigns match these filters for the selected period.</p>
        </Panel>}

        <div className="flex items-center justify-between text-xs text-slate-500">
          <span>{number(campaignReports.total)} campaigns · Showing {campaignReports.total ? campaignReports.offset + 1 : 0}–{Math.min(campaignReports.offset + campaignReports.items.length, campaignReports.total)}</span>
          <div className="flex gap-2">
            <button type="button" disabled={campaignReports.offset === 0}
              onClick={() => setCampaignOffset(Math.max(0, campaignOffset - 25))}
              className="rounded border px-3 py-1.5 disabled:opacity-40">Previous</button>
            <button type="button" disabled={campaignReports.offset + campaignReports.items.length >= campaignReports.total}
              onClick={() => setCampaignOffset(campaignOffset + 25)}
              className="rounded border px-3 py-1.5 disabled:opacity-40">Next</button>
          </div>
        </div>
      </>}
    </>}

  </div>
}
