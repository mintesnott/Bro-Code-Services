import { useEffect, useMemo, useState } from 'react'
import {
  Bar, BarChart, CartesianGrid, Cell, Legend, Line, LineChart, Pie,
  PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'
import { apiRequest } from '../api/client'
import { useAuth } from '../auth/useAuth'

type Period = 'day' | 'week' | 'month' | 'year' | 'custom'
interface TrendPoint { bucket: string; count: number }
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
const dateLabel = (s: string) => new Intl.DateTimeFormat('en', {
  dateStyle: 'medium', timeZone: 'Africa/Addis_Ababa',
}).format(new Date(`${s}T12:00:00+03:00`))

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

export default function ReportsPage() {
  const { token } = useAuth()
  const [period, setPeriod] = useState<Period>('month')
  const [startDate, setStartDate] = useState('')
  const [endDate, setEndDate] = useState('')
  const [data, setData] = useState<Report | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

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

    {loading && <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">Loading report data...</div>}
    {error && <div className="rounded-xl border border-red-200 bg-red-50 p-5">
      <p className="text-sm font-semibold text-red-700">Report could not be loaded</p>
      <p className="mt-1 text-sm text-red-600">{error}</p></div>}

    {data && !loading && !error && <>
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
  </div>
}
