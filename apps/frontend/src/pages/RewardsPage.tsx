import { useCallback, useEffect, useMemo, useState } from 'react'
import { apiRequest } from '../api/client'
import { useAuth } from '../auth/useAuth'

type Tab = 'campaigns' | 'services' | 'claims' | 'transactions'
type CampaignType = 'referral' | 'discount'
type RewardType = 'percentage' | 'fixed_amount' | 'store_credit' | 'free_addon' | 'physical_gift'

interface Service {
  id: string
  name: string
  description: string | null
  sort_order: number
  is_active: boolean
}

interface Campaign {
  id: string
  name: string
  description: string | null
  campaign_type: CampaignType
  reward_type: RewardType
  reward_value: string
  reward_cost: string
  currency: string
  max_discount_amount: string | null
  minimum_purchase_amount: string | null
  minimum_paid_orders: number
  referrals_required: number
  minimum_service_amount: string | null
  eligible_service_ids: string[]
  max_claims: number | null
  max_winners: number | null
  budget_limit: string
  reserved_budget: string
  spent_budget: string
  starts_at: string
  ends_at: string | null
  is_active: boolean
}

interface Claim {
  id: string
  campaign_id: string
  customer_id: string
  status: string
  reserved_cost: string
  actual_cost: string
  claimed_at: string
  expires_at: string | null
  rejection_reason: string | null
}

interface Customer {
  id: string
  telegram_id: number | null
  full_name: string
  telegram_username: string | null
  phone: string | null
  is_blocked: boolean
}

interface TransactionResult {
  transaction: {
    id: string
    customer_id: string
    service_id: string
    amount: string
    currency: string
    reference: string | null
    created_at: string
  }
  referrals_qualified: number
  rewards_issued: number
}

const inputClass =
  'mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2.5 text-sm outline-none focus:border-blue-500 focus:ring-2 focus:ring-blue-100'
const labelClass = 'block text-xs font-semibold text-slate-600'

const campaignTypes: CampaignType[] = ['referral', 'discount']

const rewardTypes: RewardType[] = [
  'percentage', 'fixed_amount', 'store_credit', 'free_addon',
  'physical_gift',
]

const emptyCampaign = {
  name: '',
  description: '',
  campaign_type: 'referral' as CampaignType,
  reward_type: 'store_credit' as RewardType,
  reward_value: '10',
  reward_cost: '10',
  currency: 'ETB',
  max_discount_amount: '',
  minimum_purchase_amount: '',
  minimum_paid_orders: '0',
  referrals_required: '3',
  minimum_service_amount: '',
  eligible_service_ids: [] as string[],
  max_claims: '',
  max_winners: '',
  budget_limit: '100',
  starts_at: '',
  ends_at: '',
}

function label(value: string) {
  return value.replaceAll('_', ' ').replace(/\b\w/g, (letter) => letter.toUpperCase())
}

function claimStatusMessage(claim: Claim): string {
  switch (claim.status) {
    case 'reserved':
      return 'Reserved. Waiting for admin approval.'
    case 'approved':
      return 'Approved. Waiting for the reward to be fulfilled.'
    case 'fulfilled':
      return 'Fulfilled. The reward has been delivered.'
    case 'redeemed':
      return 'Redeemed. This reward has already been used.'
    case 'rejected':
      return claim.rejection_reason
        ? `Rejected: ${claim.rejection_reason}`
        : 'Rejected. The claim remains in history; an eligible replacement may be issued.'
    case 'cancelled':
      return 'Cancelled. No further action is available.'
    case 'expired':
      return 'Expired. No further action is available.'
    default:
      return 'No further action is available for this claim.'
  }
}

function claimActionSuccessMessage(action: 'approve' | 'fulfill' | 'reject') {
  switch (action) {
    case 'approve':
      return 'Claim approved. It is now waiting for fulfillment.'
    case 'fulfill':
      return 'Claim fulfilled. The reward has been marked as delivered.'
    case 'reject':
      return 'Claim rejected. Its history is retained; an eligible replacement may be issued later.'
  }
}

function money(value: string | number, currency = 'ETB') {
  return `${Number(value).toLocaleString('en', { maximumFractionDigits: 2 })} ${currency}`
}

function dateTime(value: string) {
  return new Intl.DateTimeFormat('en', {
    dateStyle: 'medium',
    timeStyle: 'short',
    timeZone: 'Africa/Addis_Ababa',
  }).format(new Date(value))
}

function toLocalDateTimeInput(value: string) {
  const date = new Date(value)
  return new Date(date.getTime() - date.getTimezoneOffset() * 60000)
    .toISOString()
    .slice(0, 16)
}

function Badge({ active, children }: { active: boolean; children: React.ReactNode }) {
  return (
    <span className={`inline-flex rounded-full px-2.5 py-1 text-[11px] font-semibold ${
      active ? 'bg-green-50 text-green-700' : 'bg-slate-100 text-slate-600'
    }`}>
      {children}
    </span>
  )
}

function Modal({
  title,
  onClose,
  children,
}: {
  title: string
  onClose: () => void
  children: React.ReactNode
}) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/50 p-4">
      <div className="max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-2xl bg-white shadow-xl">
        <div className="sticky top-0 flex items-center justify-between border-b border-slate-100 bg-white px-5 py-4">
          <h3 className="font-bold text-brand-dark">{title}</h3>
          <button type="button" onClick={onClose} className="text-xl text-slate-400 hover:text-slate-700">×</button>
        </div>
        <div className="p-5">{children}</div>
      </div>
    </div>
  )
}

export default function RewardsPage() {
  const { token, admin } = useAuth()
  const isSuperAdmin = admin?.role === 'super_admin'

  const [tab, setTab] = useState<Tab>('campaigns')
  const [campaigns, setCampaigns] = useState<Campaign[]>([])
  const [services, setServices] = useState<Service[]>([])
  const [claims, setClaims] = useState<Claim[]>([])
  const [loading, setLoading] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')
  const [reload, setReload] = useState(0)

  const [campaignModal, setCampaignModal] = useState(false)
  const [editingCampaign, setEditingCampaign] = useState<Campaign | null>(null)
  const [campaignForm, setCampaignForm] = useState(emptyCampaign)

  const [serviceModal, setServiceModal] = useState(false)
  const [editingService, setEditingService] = useState<Service | null>(null)
  const [serviceForm, setServiceForm] = useState({ name: '', description: '', sort_order: '0', is_active: true })

  const [claimStatus, setClaimStatus] = useState('all')
  const [customerSearch, setCustomerSearch] = useState('')
  const [customers, setCustomers] = useState<Customer[]>([])
  const [customerSearchLoading, setCustomerSearchLoading] = useState(false)
  const [customerSearchError, setCustomerSearchError] = useState('')
  const [selectedCustomer, setSelectedCustomer] = useState<Customer | null>(null)
  const [transactionForm, setTransactionForm] = useState({
    service_id: '',
    amount: '0',
    currency: 'ETB',
    reference: '',
    note: '',
  })
  const [transactionResult, setTransactionResult] = useState<TransactionResult | null>(null)

  const refresh = () => setReload((value) => value + 1)

  const loadData = useCallback(async () => {
    if (!token) return
    setLoading(true)
    setError('')

    try {
      if (tab === 'campaigns') {
        const [campaignResult, serviceResult] = await Promise.all([
          apiRequest<Campaign[]>('/admin/campaigns?limit=100', {}, token),
          apiRequest<Service[]>('/admin/services', {}, token),
        ])

        setCampaigns(campaignResult)
        setServices(serviceResult)
      } else if (tab === 'services') {
        const result = await apiRequest<Service[]>(
          `/admin/services${isSuperAdmin ? '?include_inactive=true' : ''}`,
          {},
          token,
        )
        setServices(result)
      } else if (tab === 'claims') {
        const params = new URLSearchParams({ limit: '100' })
        if (claimStatus !== 'all') params.set('status', claimStatus)
        const result = await apiRequest<Claim[]>(`/admin/reward-claims?${params}`, {}, token)
        setClaims(result)
      } else {
        const result = await apiRequest<Service[]>('/admin/services', {}, token)
        setServices(result)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load rewards data.')
    } finally {
      setLoading(false)
    }
  }, [token, tab, claimStatus, isSuperAdmin])

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void loadData()
    }, 0)

    return () => window.clearTimeout(timer)
  }, [loadData, reload])

  useEffect(() => {
    if (tab !== 'transactions' || !token) return
    const term = customerSearch.trim()

    if (term.length < 2) return

    let active = true

    const timer = window.setTimeout(async () => {
      try {
        const result = await apiRequest<Customer[]>(
          `/admin/customers?search=${encodeURIComponent(term)}&limit=20`,
          {},
          token,
        )
        if (active) setCustomers(result)
      } catch (err) {
        if (active) {
          setCustomerSearchError(
            err instanceof Error ? err.message : 'Customer search failed.',
          )
        }
      } finally {
        if (active) setCustomerSearchLoading(false)
      }
    }, 300)

    return () => {
      active = false
      window.clearTimeout(timer)
    }
  }, [customerSearch, token, tab])

  const stats = useMemo(() => ({
    activeCampaigns: campaigns.filter((item) => item.is_active).length,
    totalBudget: campaigns.reduce((sum, item) => sum + Number(item.budget_limit), 0),
    reservedBudget: campaigns.reduce((sum, item) => sum + Number(item.reserved_budget), 0),
    spentBudget: campaigns.reduce((sum, item) => sum + Number(item.spent_budget), 0),
  }), [campaigns])

  function openNewCampaign() {
    setEditingCampaign(null)
    setCampaignForm({
      ...emptyCampaign,
      starts_at: new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 16),
    })
    setCampaignModal(true)
  }

  function openEditCampaign(item: Campaign) {
    setEditingCampaign(item)
    setCampaignForm({
      name: item.name,
      description: item.description ?? '',
      campaign_type: item.campaign_type,
      reward_type: item.reward_type,
      reward_value: item.reward_value,
      reward_cost: item.reward_cost,
      currency: item.currency,
      max_discount_amount: item.max_discount_amount ?? '',
      minimum_purchase_amount: item.minimum_purchase_amount ?? '',
      minimum_paid_orders: String(item.minimum_paid_orders),
      referrals_required: String(item.referrals_required),
      minimum_service_amount: item.minimum_service_amount ?? '',
      eligible_service_ids: item.eligible_service_ids,
      max_claims: item.max_claims === null ? '' : String(item.max_claims),
      max_winners: item.max_winners === null ? '' : String(item.max_winners),
      budget_limit: item.budget_limit,
      starts_at: toLocalDateTimeInput(item.starts_at),
      ends_at: item.ends_at ? toLocalDateTimeInput(item.ends_at) : '',
    })
    setCampaignModal(true)
  }

  function campaignPayload() {
    const form = campaignForm
    const payload: Record<string, unknown> = {
      name: form.name.trim(),
      description: form.description.trim() || null,
      campaign_type: form.campaign_type,
      reward_type: form.reward_type,
      reward_value: form.reward_value,
      reward_cost: form.reward_cost,
      currency: form.currency.toUpperCase(),
      minimum_paid_orders: Number(form.minimum_paid_orders),
      referrals_required: Number(form.referrals_required),
      eligible_service_ids: form.campaign_type === 'referral' ? form.eligible_service_ids : [],
      max_claims: form.max_claims ? Number(form.max_claims) : null,
      max_winners: form.max_winners ? Number(form.max_winners) : null,
      budget_limit: form.budget_limit,
      starts_at: new Date(form.starts_at).toISOString(),
      ends_at: form.ends_at ? new Date(form.ends_at).toISOString() : null,
      max_discount_amount: form.max_discount_amount || null,
      minimum_purchase_amount: form.minimum_purchase_amount || null,
      minimum_service_amount: form.campaign_type === 'referral' ? form.minimum_service_amount || null : null,
    }
    return payload
  }

  async function saveCampaign(event: React.FormEvent) {
    event.preventDefault()
    if (!token || saving) return
    setSaving(true)
    setError('')
    setSuccess('')

    try {
      const payload = campaignPayload()
      await apiRequest(
        editingCampaign ? `/admin/campaigns/${editingCampaign.id}` : '/admin/campaigns',
        {
          method: editingCampaign ? 'PATCH' : 'POST',
          body: JSON.stringify(payload),
        },
        token,
      )
      setCampaignModal(false)
      setSuccess(editingCampaign ? 'Campaign updated.' : 'Campaign created. Activate it when ready.')
      refresh()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to save campaign.')
    } finally {
      setSaving(false)
    }
  }

  async function campaignAction(item: Campaign, action: 'activate' | 'deactivate') {
    if (!token) return
    if (action === 'deactivate' && !window.confirm(`Deactivate "${item.name}"?`)) return
    setError('')
    try {
      await apiRequest(`/admin/campaigns/${item.id}/${action}`, { method: 'POST' }, token)
      setSuccess(`Campaign ${action}d.`)
      refresh()
    } catch (err) {
      setError(err instanceof Error ? err.message : `Unable to ${action} campaign.`)
    }
  }

  function openNewService() {
    setEditingService(null)
    setServiceForm({ name: '', description: '', sort_order: '0', is_active: true })
    setServiceModal(true)
  }

  function openEditService(item: Service) {
    setEditingService(item)
    setServiceForm({
      name: item.name,
      description: item.description ?? '',
      sort_order: String(item.sort_order),
      is_active: item.is_active,
    })
    setServiceModal(true)
  }

  async function saveService(event: React.FormEvent) {
    event.preventDefault()
    if (!token || saving) return
    setSaving(true)
    setError('')
    try {
      await apiRequest(
        editingService ? `/admin/services/${editingService.id}` : '/admin/services',
        {
          method: editingService ? 'PATCH' : 'POST',
          body: JSON.stringify({
            name: serviceForm.name.trim(),
            description: serviceForm.description.trim() || null,
            sort_order: Number(serviceForm.sort_order),
            is_active: serviceForm.is_active,
          }),
        },
        token,
      )
      setServiceModal(false)
      setSuccess('Service saved.')
      refresh()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to save service.')
    } finally {
      setSaving(false)
    }
  }

  async function toggleService(item: Service) {
    if (!token) return
    try {
      await apiRequest(
        `/admin/services/${item.id}`,
        { method: 'PATCH', body: JSON.stringify({ is_active: !item.is_active }) },
        token,
      )
      refresh()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to update service.')
    }
  }

  async function claimAction(item: Claim, action: 'approve' | 'fulfill' | 'reject') {
    if (!token) return
    let body: string | undefined
    if (action === 'reject') {
      const reason = window.prompt('Reason for rejecting this claim:')
      if (!reason?.trim()) return
      body = JSON.stringify({ reason: reason.trim() })
    }
    if (!window.confirm(`${label(action)} this reward claim?`)) return

    try {
      await apiRequest(
        `/admin/reward-claims/${item.id}/${action}`,
        { method: 'POST', ...(body ? { body } : {}) },
        token,
      )
      setSuccess(claimActionSuccessMessage(action))
      refresh()
    } catch (err) {
      setError(err instanceof Error ? err.message : `Unable to ${action} claim.`)
    }
  }

  async function recordTransaction(event: React.FormEvent) {
    event.preventDefault()
    if (!token || !selectedCustomer || !transactionForm.service_id || saving) return
    setSaving(true)
    setError('')
    setSuccess('')
    setTransactionResult(null)

    try {
      const result = await apiRequest<TransactionResult>(
        '/admin/service-transactions',
        {
          method: 'POST',
          body: JSON.stringify({
            customer_id: selectedCustomer.id,
            service_id: transactionForm.service_id,
            amount: transactionForm.amount,
            currency: transactionForm.currency.toUpperCase(),
            reference: transactionForm.reference.trim() || null,
            note: transactionForm.note.trim() || null,
          }),
        },
        token,
      )
      setTransactionResult(result)
      setSuccess(
        selectedCustomer.is_blocked
          ? 'Service transaction recorded. This blocked customer did not qualify their own referral, but the transaction may still trigger reward retries for other eligible referrers.'
          : 'Service transaction recorded successfully.',
      )
      setSelectedCustomer(null)
      setCustomerSearch('')
      setTransactionForm({
        service_id: '',
        amount: '0',
        currency: 'ETB',
        reference: '',
        note: '',
      })
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to record service transaction.')
    } finally {
      setSaving(false)
    }
  }

  const tabs: { id: Tab; title: string }[] = [
    { id: 'campaigns', title: 'Campaigns' },
    ...(isSuperAdmin ? [{ id: 'services' as Tab, title: 'Services' }] : []),
    { id: 'claims', title: 'Reward claims' },
    { id: 'transactions', title: 'Service transactions' },
  ]

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <h2 className="text-2xl font-extrabold text-brand-dark">Rewards Management</h2>
          <p className="mt-1 text-sm text-slate-500">
            Manage campaigns, referral services, reward claims and completed services.
          </p>
        </div>
        {tab === 'campaigns' && (
          <button onClick={openNewCampaign} className="rounded-lg bg-brand px-4 py-2.5 text-sm font-semibold text-white hover:opacity-90">
            + Create campaign
          </button>
        )}
        {tab === 'services' && isSuperAdmin && (
          <button onClick={openNewService} className="rounded-lg bg-brand px-4 py-2.5 text-sm font-semibold text-white hover:opacity-90">
            + Add service
          </button>
        )}
      </div>

      {error && (
        <div className="flex items-center justify-between gap-3 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">
          <span>{error}</span>
          <button onClick={() => setError('')} className="font-bold">×</button>
        </div>
      )}
      {success && (
        <div className="flex items-center justify-between gap-3 rounded-lg border border-green-200 bg-green-50 p-3 text-sm text-green-700">
          <span>{success}</span>
          <button onClick={() => setSuccess('')} className="font-bold">×</button>
        </div>
      )}

      <div className="flex gap-2 overflow-x-auto border-b border-slate-200">
        {tabs.map((item) => (
          <button
            key={item.id}
            onClick={() => { setTab(item.id); setError(''); setSuccess('') }}
            className={`shrink-0 border-b-2 px-4 py-3 text-sm font-semibold ${
              tab === item.id ? 'border-brand text-brand' : 'border-transparent text-slate-500 hover:text-slate-800'
            }`}
          >
            {item.title}
          </button>
        ))}
      </div>

      {tab === 'campaigns' && (
        <>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            {[
              ['Campaigns', campaigns.length],
              ['Active campaigns', stats.activeCampaigns],
              ['Reserved budget', money(stats.reservedBudget)],
              ['Spent budget', money(stats.spentBudget)],
            ].map(([title, value]) => (
              <div key={String(title)} className="rounded-xl border border-slate-200 bg-white p-4">
                <p className="text-xs text-slate-500">{title}</p>
                <p className="mt-1 text-xl font-bold text-brand-dark">{value}</p>
              </div>
            ))}
          </div>
          <div className="overflow-hidden rounded-xl border border-slate-200 bg-white">
            {loading ? <div className="p-10 text-center text-sm text-slate-500">Loading campaigns...</div> :
              campaigns.length === 0 ? <div className="p-10 text-center text-sm text-slate-500">No campaigns created yet.</div> :
              <div className="overflow-x-auto">
                <table className="w-full min-w-[950px] text-left text-sm">
                  <thead className="bg-slate-50 text-xs uppercase text-slate-500">
                    <tr>
                      <th className="px-5 py-3">Campaign</th>
                      <th className="px-5 py-3">Type</th>
                      <th className="px-5 py-3">Reward</th>
                      <th className="px-5 py-3">Budget</th>
                      <th className="px-5 py-3">Period</th>
                      <th className="px-5 py-3">Status</th>
                      <th className="px-5 py-3 text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {campaigns.map((item) => (
                      <tr key={item.id} className="hover:bg-slate-50">
                        <td className="px-5 py-4">
                          <p className="font-semibold text-brand-dark">{item.name}</p>
                          <p className="mt-1 text-xs text-slate-500">{item.description || 'No description'}</p>
                        </td>
                        <td className="px-5 py-4 text-slate-600">{label(item.campaign_type)}</td>
                        <td className="px-5 py-4 text-slate-600">{label(item.reward_type)} · {item.reward_value}</td>
                        <td className="px-5 py-4 text-slate-600">
                          <p>{money(item.budget_limit, item.currency)}</p>
                          <p className="mt-1 text-xs text-slate-400">Spent {money(item.spent_budget, item.currency)}</p>
                        </td>
                        <td className="px-5 py-4 text-xs text-slate-500">
                          {dateTime(item.starts_at)}
                          <p className="mt-1">{item.ends_at ? dateTime(item.ends_at) : 'No end date'}</p>
                        </td>
                        <td className="px-5 py-4"><Badge active={item.is_active}>{item.is_active ? 'Active' : 'Inactive'}</Badge></td>
                        <td className="px-5 py-4">
                          <div className="flex justify-end gap-2">
                            {!item.is_active && (
                              <button onClick={() => openEditCampaign(item)} className="rounded-md border border-slate-200 px-2.5 py-1.5 text-xs font-semibold hover:bg-slate-100">Edit</button>
                            )}
                            <button onClick={() => void campaignAction(item, item.is_active ? 'deactivate' : 'activate')} className="rounded-md border border-slate-200 px-2.5 py-1.5 text-xs font-semibold hover:bg-slate-100">
                              {item.is_active ? 'Deactivate' : 'Activate'}
                            </button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            }
          </div>
        </>
      )}

      {tab === 'services' && isSuperAdmin && (
        <div className="overflow-hidden rounded-xl border border-slate-200 bg-white">
          {loading ? <div className="p-10 text-center text-sm text-slate-500">Loading services...</div> :
            services.length === 0 ? <div className="p-10 text-center text-sm text-slate-500">No services created yet.</div> :
            <div className="overflow-x-auto">
              <table className="w-full min-w-[650px] text-left text-sm">
                <thead className="bg-slate-50 text-xs uppercase text-slate-500">
                  <tr><th className="px-5 py-3">Service</th><th className="px-5 py-3">Sort order</th><th className="px-5 py-3">Status</th><th className="px-5 py-3 text-right">Actions</th></tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {services.map((item) => (
                    <tr key={item.id} className="hover:bg-slate-50">
                      <td className="px-5 py-4">
                        <p className="font-semibold text-brand-dark">{item.name}</p>
                        <p className="mt-1 text-xs text-slate-500">{item.description || 'No description'}</p>
                      </td>
                      <td className="px-5 py-4 text-slate-600">{item.sort_order}</td>
                      <td className="px-5 py-4"><Badge active={item.is_active}>{item.is_active ? 'Active' : 'Inactive'}</Badge></td>
                      <td className="px-5 py-4">
                        <div className="flex justify-end gap-2">
                          <button onClick={() => openEditService(item)} className="rounded-md border border-slate-200 px-2.5 py-1.5 text-xs font-semibold">Edit</button>
                          <button onClick={() => void toggleService(item)} className="rounded-md border border-slate-200 px-2.5 py-1.5 text-xs font-semibold">{item.is_active ? 'Deactivate' : 'Activate'}</button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          }
        </div>
      )}

      {tab === 'claims' && (
        <>
          <div className="flex flex-col gap-3 sm:flex-row">
            <select value={claimStatus} onChange={(event) => setClaimStatus(event.target.value)} className={`${inputClass} mt-0 sm:max-w-xs`}>
              <option value="all">All statuses</option>
              {['reserved', 'approved', 'fulfilled', 'rejected', 'redeemed', 'cancelled', 'expired'].map((value) => <option key={value} value={value}>{label(value)}</option>)}
            </select>
            <button onClick={refresh} className="rounded-lg border border-slate-300 px-4 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50">Refresh</button>
          </div>
          <div className="overflow-hidden rounded-xl border border-slate-200 bg-white">
            {loading ? <div className="p-10 text-center text-sm text-slate-500">Loading reward claims...</div> :
              claims.length === 0 ? <div className="p-10 text-center text-sm text-slate-500">No reward claims found.</div> :
              <div className="overflow-x-auto">
                <table className="w-full min-w-[850px] text-left text-sm">
                  <thead className="bg-slate-50 text-xs uppercase text-slate-500">
                    <tr><th className="px-5 py-3">Claim</th><th className="px-5 py-3">Customer ID</th><th className="px-5 py-3">Campaign ID</th><th className="px-5 py-3">Reserved</th><th className="px-5 py-3">Status</th><th className="px-5 py-3 text-right">Actions</th></tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {claims.map((item) => (
                      <tr key={item.id}>
                        <td className="px-5 py-4"><p className="font-semibold text-brand-dark">{item.id.slice(0, 8)}</p><p className="mt-1 text-xs text-slate-400">{dateTime(item.claimed_at)}</p></td>
                        <td className="px-5 py-4 font-mono text-xs text-slate-500">{item.customer_id.slice(0, 12)}…</td>
                        <td className="px-5 py-4 font-mono text-xs text-slate-500">{item.campaign_id.slice(0, 12)}…</td>
                        <td className="px-5 py-4 text-slate-600">{money(item.reserved_cost)}</td>
                        <td className="px-5 py-4">
                          <Badge active={item.status === 'approved' || item.status === 'fulfilled'}>
                            {label(item.status)}
                          </Badge>
                          <p className="mt-1 max-w-xs text-xs text-slate-500">
                            {claimStatusMessage(item)}
                          </p>
                        </td>
                        <td className="px-5 py-4">
                          <div className="flex flex-wrap justify-end gap-2">
                            {item.status === 'reserved' && <button onClick={() => void claimAction(item, 'approve')} className="rounded-md border border-green-200 px-2.5 py-1.5 text-xs font-semibold text-green-700">Approve</button>}
                            {item.status === 'approved' && <button onClick={() => void claimAction(item, 'fulfill')} className="rounded-md border border-blue-200 px-2.5 py-1.5 text-xs font-semibold text-blue-700">Fulfill</button>}
                            {['reserved', 'approved'].includes(item.status) && <button onClick={() => void claimAction(item, 'reject')} className="rounded-md border border-red-200 px-2.5 py-1.5 text-xs font-semibold text-red-600">Reject</button>}
                            {!['reserved', 'approved'].includes(item.status) && (
                              <span className="text-xs text-slate-400">No actions available</span>
                            )}
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            }
          </div>
        </>
      )}

      {tab === 'transactions' && (
        <div className="grid gap-5 xl:grid-cols-[1fr_1fr]">
          <section className="rounded-xl border border-slate-200 bg-white p-5">
            <h3 className="font-bold text-brand-dark">Find customer</h3>
            <p className="mt-1 text-xs text-slate-500">Search by customer name, Telegram ID, username or phone number.</p>
            <input
              value={customerSearch}
              onChange={(event) => {
                const value = event.target.value
                setCustomerSearch(value)
                setSelectedCustomer(null)
                setCustomers([])
                setCustomerSearchError('')
                setCustomerSearchLoading(value.trim().length >= 2)
              }}
              placeholder="Enter at least 2 characters..."
              className={inputClass}
            />
            <div className="mt-3 space-y-2">
              {customerSearchLoading && (
                <p className="rounded-lg bg-blue-50 p-3 text-xs text-blue-700">
                  Searching customers...
                </p>
              )}
              {customerSearchError && (
                <p className="rounded-lg bg-red-50 p-3 text-xs text-red-700">
                  {customerSearchError}
                </p>
              )}
              {customers.map((customer) => (
                <button key={customer.id} onClick={() => { setSelectedCustomer(customer); setCustomers([]) }} className="w-full rounded-lg border border-slate-200 p-3 text-left hover:border-blue-300 hover:bg-blue-50">
                  <div className="flex flex-wrap items-center gap-2">
                    <p className="text-sm font-semibold text-brand-dark">{customer.full_name}</p>
                    {customer.is_blocked && (
                      <span className="rounded-full bg-amber-100 px-2 py-0.5 text-xs font-semibold text-amber-800">Blocked</span>
                    )}
                  </div>
                  <p className="mt-1 text-xs text-slate-500">
                    {customer.telegram_id ? `Telegram: ${customer.telegram_id}` : 'No Telegram ID'}
                    {customer.phone ? ` · ${customer.phone}` : ''}
                    {customer.telegram_username ? ` · @${customer.telegram_username}` : ''}
                  </p>
                </button>
              ))}
              {customerSearch.trim().length >= 2 &&
                !customerSearchLoading &&
                !customerSearchError &&
                customers.length === 0 &&
                !selectedCustomer && (
                  <p className="rounded-lg bg-slate-50 p-3 text-xs text-slate-500">
                    No matching customer found.
                  </p>
                )}
            </div>
            {selectedCustomer && (
              <div className="mt-4 rounded-lg border border-green-200 bg-green-50 p-3">
                <p className="text-xs font-semibold text-green-700">Selected customer</p>
                <p className="mt-1 font-bold text-brand-dark">{selectedCustomer.full_name}</p>
                <p className="mt-1 text-xs text-slate-600">{selectedCustomer.phone || selectedCustomer.telegram_id || 'Customer record selected'}</p>
                {selectedCustomer.is_blocked && (
                  <p className="mt-3 rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs leading-5 text-amber-900">
                    <strong>Blocked customer:</strong> You can record this transaction, but it will not qualify this customer's referral. It may still trigger reward retries for other eligible referrers.
                  </p>
                )}
                <button onClick={() => setSelectedCustomer(null)} className="mt-2 text-xs font-semibold text-red-600">Change customer</button>
              </div>
            )}
          </section>

          <section className="rounded-xl border border-slate-200 bg-white p-5">
            <h3 className="font-bold text-brand-dark">Record completed service</h3>
            <p className="mt-1 text-xs text-slate-500">Only services configured in an active referral campaign can qualify referrals.</p>
            <form onSubmit={(event) => void recordTransaction(event)} className="mt-4 space-y-4">
              <div>
                <label className={labelClass}>Service *</label>
                <select required value={transactionForm.service_id} onChange={(event) => setTransactionForm({ ...transactionForm, service_id: event.target.value })} className={inputClass}>
                  <option value="">Select service</option>
                  {services.filter((item) => item.is_active).map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
                </select>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div><label className={labelClass}>Amount</label><input type="number" min="0" step="0.01" value={transactionForm.amount} onChange={(event) => setTransactionForm({ ...transactionForm, amount: event.target.value })} className={inputClass} /></div>
                <div><label className={labelClass}>Currency</label><input maxLength={3} value={transactionForm.currency} onChange={(event) => setTransactionForm({ ...transactionForm, currency: event.target.value })} className={inputClass} /></div>
              </div>
              <div><label className={labelClass}>Reference (optional)</label><input maxLength={120} value={transactionForm.reference} onChange={(event) => setTransactionForm({ ...transactionForm, reference: event.target.value })} className={inputClass} /></div>
              <div><label className={labelClass}>Note (optional)</label><textarea rows={3} maxLength={2000} value={transactionForm.note} onChange={(event) => setTransactionForm({ ...transactionForm, note: event.target.value })} className={inputClass} /></div>
              <button disabled={!selectedCustomer || !transactionForm.service_id || saving} className="w-full rounded-lg bg-brand px-4 py-2.5 text-sm font-semibold text-white disabled:cursor-not-allowed disabled:opacity-50">
                {saving ? 'Recording...' : 'Record service transaction'}
              </button>
              {!selectedCustomer && <p className="text-xs text-amber-700">Select a customer before recording.</p>}
            </form>
          </section>
        </div>
      )}

      {transactionResult && (
        <section className="rounded-xl border border-green-200 bg-green-50 p-5">
          <h3 className="font-bold text-green-800">Transaction recorded</h3>
          <div className="mt-3 grid gap-3 sm:grid-cols-3">
            <div><p className="text-xs text-green-700">Transaction amount</p><p className="mt-1 font-bold text-brand-dark">{money(transactionResult.transaction.amount, transactionResult.transaction.currency)}</p></div>
            <div><p className="text-xs text-green-700">Referrals qualified</p><p className="mt-1 text-2xl font-extrabold text-brand-dark">{transactionResult.referrals_qualified}</p></div>
            <div><p className="text-xs text-green-700">Rewards issued</p><p className="mt-1 text-2xl font-extrabold text-brand-dark">{transactionResult.rewards_issued}</p></div>
          </div>
        </section>
      )}

      {campaignModal && (
        <Modal title={editingCampaign ? 'Edit campaign' : 'Create campaign'} onClose={() => setCampaignModal(false)}>
          <form onSubmit={(event) => void saveCampaign(event)} className="space-y-4">
            <div><label className={labelClass}>Campaign name *</label><input required maxLength={150} value={campaignForm.name} onChange={(event) => setCampaignForm({ ...campaignForm, name: event.target.value })} className={inputClass} /></div>
            <div><label className={labelClass}>Description</label><textarea rows={2} value={campaignForm.description} onChange={(event) => setCampaignForm({ ...campaignForm, description: event.target.value })} className={inputClass} /></div>
            <div className="grid gap-3 sm:grid-cols-2">
              <div><label className={labelClass}>Campaign type *</label><select disabled={!!editingCampaign} value={campaignForm.campaign_type} onChange={(event) => {
                const campaign_type = event.target.value as CampaignType
                setCampaignForm({
                  ...campaignForm,
                  campaign_type,
                  reward_type: campaign_type === 'discount' ? 'fixed_amount' : 'store_credit',
                })
              }} className={inputClass}>{campaignTypes.map((item) => <option key={item} value={item}>{label(item)}</option>)}</select></div>
              <div><label className={labelClass}>Reward type *</label><select value={campaignForm.reward_type} onChange={(event) => setCampaignForm({ ...campaignForm, reward_type: event.target.value as RewardType })} className={inputClass}>{rewardTypes.filter((item) => campaignForm.campaign_type === 'discount' ? ['percentage', 'fixed_amount'].includes(item) : item !== 'percentage' && item !== 'fixed_amount').map((item) => <option key={item} value={item}>{label(item)}</option>)}</select></div>
            </div>
            <div className="grid gap-3 sm:grid-cols-3">
              <div><label className={labelClass}>Reward value *</label><input required type="number" min="0" step="0.01" value={campaignForm.reward_value} onChange={(event) => setCampaignForm({ ...campaignForm, reward_value: event.target.value })} className={inputClass} /></div>
              <div><label className={labelClass}>Reward cost *</label><input required type="number" min="0.01" step="0.01" value={campaignForm.reward_cost} onChange={(event) => setCampaignForm({ ...campaignForm, reward_cost: event.target.value })} className={inputClass} /></div>
              <div><label className={labelClass}>Currency</label><input required minLength={3} maxLength={3} value={campaignForm.currency} onChange={(event) => setCampaignForm({ ...campaignForm, currency: event.target.value })} className={inputClass} /></div>
            </div>
            {campaignForm.campaign_type === 'discount' && (
              <div className="grid gap-3 sm:grid-cols-2">
                {campaignForm.reward_type === 'percentage' && <div><label className={labelClass}>Maximum discount amount *</label><input required type="number" min="0.01" step="0.01" value={campaignForm.max_discount_amount} onChange={(event) => setCampaignForm({ ...campaignForm, max_discount_amount: event.target.value })} className={inputClass} /></div>}
                <div><label className={labelClass}>Minimum purchase amount</label><input type="number" min="0" step="0.01" value={campaignForm.minimum_purchase_amount} onChange={(event) => setCampaignForm({ ...campaignForm, minimum_purchase_amount: event.target.value })} className={inputClass} /></div>
              </div>
            )}
            {campaignForm.campaign_type === 'referral' && (
              <>
                <div><label className={labelClass}>Successful referrals required</label><input required type="number" min="1" value={campaignForm.referrals_required} onChange={(event) => setCampaignForm({ ...campaignForm, referrals_required: event.target.value })} className={inputClass} /></div>
                <div><label className={labelClass}>Minimum service amount</label><input type="number" min="0" step="0.01" value={campaignForm.minimum_service_amount} onChange={(event) => setCampaignForm({ ...campaignForm, minimum_service_amount: event.target.value })} className={inputClass} /></div>
                <div>
                  <label className={labelClass}>Eligible services *</label>
                  <div className="mt-2 grid gap-2 rounded-lg border border-slate-200 p-3 sm:grid-cols-2">
                    {services.filter((item) => item.is_active).map((item) => (
                      <label key={item.id} className="flex items-center gap-2 text-sm text-slate-700">
                        <input type="checkbox" checked={campaignForm.eligible_service_ids.includes(item.id)} onChange={(event) => setCampaignForm((current) => ({ ...current, eligible_service_ids: event.target.checked ? [...current.eligible_service_ids, item.id] : current.eligible_service_ids.filter((id) => id !== item.id) }))} />
                        {item.name}
                      </label>
                    ))}
                    {services.filter((item) => item.is_active).length === 0 && <p className="text-xs text-amber-700">Create active services before creating a referral campaign.</p>}
                  </div>
                </div>
              </>
            )}
            <div className="grid gap-3 sm:grid-cols-2">
              <div><label className={labelClass}>Maximum claims (optional)</label><input type="number" min="1" value={campaignForm.max_claims} onChange={(event) => setCampaignForm({ ...campaignForm, max_claims: event.target.value })} className={inputClass} /></div>
              <div><label className={labelClass}>Budget limit *</label><input required type="number" min="0" step="0.01" value={campaignForm.budget_limit} onChange={(event) => setCampaignForm({ ...campaignForm, budget_limit: event.target.value })} className={inputClass} /></div>
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <div><label className={labelClass}>Starts at *</label><input required type="datetime-local" value={campaignForm.starts_at} onChange={(event) => setCampaignForm({ ...campaignForm, starts_at: event.target.value })} className={inputClass} /></div>
              <div><label className={labelClass}>Ends at (optional)</label><input type="datetime-local" value={campaignForm.ends_at} onChange={(event) => setCampaignForm({ ...campaignForm, ends_at: event.target.value })} className={inputClass} /></div>
            </div>
            <div className="flex justify-end gap-2 border-t border-slate-100 pt-4">
              <button type="button" onClick={() => setCampaignModal(false)} className="rounded-lg border border-slate-300 px-4 py-2 text-sm">Cancel</button>
              <button disabled={saving} className="rounded-lg bg-brand px-4 py-2 text-sm font-semibold text-white disabled:opacity-50">{saving ? 'Saving...' : 'Save campaign'}</button>
            </div>
          </form>
        </Modal>
      )}

      {serviceModal && (
        <Modal title={editingService ? 'Edit service' : 'Add service'} onClose={() => setServiceModal(false)}>
          <form onSubmit={(event) => void saveService(event)} className="space-y-4">
            <div><label className={labelClass}>Service name *</label><input required maxLength={150} value={serviceForm.name} onChange={(event) => setServiceForm({ ...serviceForm, name: event.target.value })} className={inputClass} /></div>
            <div><label className={labelClass}>Description</label><textarea rows={3} value={serviceForm.description} onChange={(event) => setServiceForm({ ...serviceForm, description: event.target.value })} className={inputClass} /></div>
            <div><label className={labelClass}>Sort order</label><input type="number" min="0" value={serviceForm.sort_order} onChange={(event) => setServiceForm({ ...serviceForm, sort_order: event.target.value })} className={inputClass} /></div>
            <label className="flex items-center gap-2 text-sm text-slate-700"><input type="checkbox" checked={serviceForm.is_active} onChange={(event) => setServiceForm({ ...serviceForm, is_active: event.target.checked })} />Active</label>
            <div className="flex justify-end gap-2 border-t border-slate-100 pt-4">
              <button type="button" onClick={() => setServiceModal(false)} className="rounded-lg border border-slate-300 px-4 py-2 text-sm">Cancel</button>
              <button disabled={saving} className="rounded-lg bg-brand px-4 py-2 text-sm font-semibold text-white disabled:opacity-50">{saving ? 'Saving...' : 'Save service'}</button>
            </div>
          </form>
        </Modal>
      )}
    </div>
  )
}
