import { useCallback, useEffect, useMemo, useState } from 'react'
import { apiRequest } from '../api/client'
import { useAuth } from '../auth/useAuth'

type Tab = 'campaigns' | 'claims' | 'deliveries' | 'referrals' | 'milestones'
type CampaignType = 'referral' | 'discount' | 'personal_gift' | 'milestone'
type RewardType = 'percentage' | 'fixed_amount' | 'store_credit' | 'free_addon' | 'physical_gift'

interface Customer {
  id: string
  telegram_id: number | null
  full_name: string
  telegram_username: string | null
  phone: string | null
  is_blocked: boolean
}

interface DeliveryInputField {
  key: string
  label: string
  required: boolean
  type: string
}

interface Delivery {
  id: string
  claim_id: string
  product_id: string
  product_name_snapshot: string
  product_details_snapshot: Record<string, unknown>
  product_input_fields_snapshot: DeliveryInputField[]
  quantity: number
  customer_snapshot: Record<string, unknown>
  status: string
  delivery_reference: string | null
  delivery_notes: string | null
  delivery_details: Record<string, string>
  created_at: string
}

interface Product {
  id: string
  name: string
  cost_price: string | null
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
  reward_product_id: string | null
  reward_quantity: number
  max_discount_amount: string | null
  minimum_purchase_amount: string | null
  minimum_paid_orders: number
  referrals_required: number
  minimum_qualifying_order_amount: string | null
  eligible_product_ids: string[]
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
  campaign_name: string
  campaign_type: CampaignType
  reward_type: RewardType
  customer_full_name: string | null
  customer_telegram_id: number | null
  customer_telegram_username: string | null
  customer_phone: string | null
  status: string
  reserved_cost: string
  actual_cost: string
  claimed_at: string
  expires_at: string | null
  rejection_reason: string | null
}

interface ProgressClaim {
  id: string
  status: string
  reserved_cost: string
  actual_cost: string
  claimed_at: string
}

interface ReferralProgress {
  id: string
  campaign_id: string
  campaign_name: string
  referrals_required: number
  referral_status: string
  created_at: string
  qualified_at: string | null
  qualifying_order_id: string | null
  referrer_customer_id: string
  referrer_full_name: string
  referrer_telegram_id: number | null
  referrer_telegram_username: string | null
  referrer_phone: string | null
  referred_customer_id: string
  referred_full_name: string
  referred_telegram_id: number | null
  referred_telegram_username: string | null
  referred_phone: string | null
  referrer_qualified_count: number
  reward_claim: ProgressClaim | null
}

interface MilestoneProgress {
  campaign_id: string
  campaign_name: string
  currency: string
  is_active: boolean
  minimum_paid_orders: number
  budget_limit: string
  reserved_budget: string
  spent_budget: string
  customer_id: string
  customer_full_name: string
  customer_telegram_id: number | null
  customer_telegram_username: string | null
  customer_phone: string | null
  completed_order_count: number
  qualifying_order_id: string | null
  qualified_at: string | null
  reward_claim: ProgressClaim | null
  allocation_status: string
}

const inputClass =
  'mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2.5 text-sm outline-none focus:border-blue-500 focus:ring-2 focus:ring-blue-100'
const labelClass = 'block text-xs font-semibold text-slate-600'

const campaignTypes: CampaignType[] = ['referral', 'discount', 'personal_gift', 'milestone']

const rewardTypes: RewardType[] = [
  'percentage', 'fixed_amount', 'store_credit', 'free_addon',
]

const emptyCampaign = {
  name: '',
  description: '',
  campaign_type: 'referral' as CampaignType,
  reward_type: 'store_credit' as RewardType,
  reward_value: '10',
  currency: 'ETB',
  reward_product_id: '',
  reward_quantity: '1',
  max_discount_amount: '',
  minimum_purchase_amount: '',
  minimum_paid_orders: '0',
  referrals_required: '3',
  minimum_qualifying_order_amount: '',
  eligible_product_ids: [] as string[],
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
      return 'Reserved while the campaign reward is being processed.'
    case 'late_reserved':
      return 'Reserved after the normal claim window.'
    case 'awarded':
      return claim.reward_type === 'store_credit'
        ? 'Awarded. Store credit is posted to the customer wallet.'
        : 'Awarded. A delivery task is available in Deliveries.'
    case 'fulfilled':
      return 'Fulfilled. The reward has been delivered.'
    case 'redeemed':
      return 'Redeemed. This reward has already been used.'
    case 'late_redeemed':
      return 'Late redemption recorded.'
    case 'rejected':
      return claim.rejection_reason ? `Rejected: ${claim.rejection_reason}` : 'Rejected.'
    case 'cancelled':
      return 'Cancelled. No further action is available.'
    case 'expired':
      return 'Expired. No further action is available.'
    default:
      return 'No further action is available for this claim.'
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
  const { token } = useAuth()

  const [tab, setTab] = useState<Tab>('campaigns')
  const [campaigns, setCampaigns] = useState<Campaign[]>([])
  const [products, setProducts] = useState<Product[]>([])
  const [claims, setClaims] = useState<Claim[]>([])
  const [deliveries, setDeliveries] = useState<Delivery[]>([])
  const [deliveryStatus, setDeliveryStatus] = useState('pending')
  const [referrals, setReferrals] = useState<ReferralProgress[]>([])
  const [referralStatus, setReferralStatus] = useState('all')
  const [referralCampaignId, setReferralCampaignId] = useState('all')
  const [milestones, setMilestones] = useState<MilestoneProgress[]>([])
  const [milestoneCampaignId, setMilestoneCampaignId] = useState('all')
  const [milestoneActive, setMilestoneActive] = useState('all')
  const [customers, setCustomers] = useState<Customer[]>([])
  const [customerSearch, setCustomerSearch] = useState('')
  const [selectedGiftCampaign, setSelectedGiftCampaign] = useState<Campaign | null>(null)
  const [selectedCustomer, setSelectedCustomer] = useState<Customer | null>(null)
  const [assignmentSaving, setAssignmentSaving] = useState(false)
  const [selectedDelivery, setSelectedDelivery] = useState<Delivery | null>(null)
  const [deliveryReference, setDeliveryReference] = useState('')
  const [deliveryNotes, setDeliveryNotes] = useState('')
  const [deliveryDetails, setDeliveryDetails] = useState<Record<string, string>>({})
  const [deliverySaving, setDeliverySaving] = useState(false)
  const [loading, setLoading] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')
  const [reload, setReload] = useState(0)
  const [currentTime, setCurrentTime] = useState(0)

  const [campaignModal, setCampaignModal] = useState(false)
  const [campaignError, setCampaignError] = useState('')
  const [pendingCampaignAction, setPendingCampaignAction] = useState<{
    item: Campaign
    action: 'activate' | 'deactivate'
  } | null>(null)
  const [campaignActionError, setCampaignActionError] = useState('')
  const [campaignActionSaving, setCampaignActionSaving] = useState(false)
  const [editingCampaign, setEditingCampaign] = useState<Campaign | null>(null)
  const [campaignForm, setCampaignForm] = useState(emptyCampaign)


  const [claimStatus, setClaimStatus] = useState('all')

  const refresh = () => setReload((value) => value + 1)

  const loadData = useCallback(async () => {
    if (!token) return
    setCurrentTime(Date.now())
    setLoading(true)
    setError('')

    try {
      if (tab === 'campaigns') {
        const [campaignResult, productResult] = await Promise.all([
          apiRequest<Campaign[]>('/admin/campaigns?limit=100', {}, token),
          apiRequest<Product[]>('/admin/products', {}, token),
        ])
        setCampaigns(campaignResult)
        setProducts(productResult)
      } else if (tab === 'claims') {
        const params = new URLSearchParams({ limit: '100' })
        if (claimStatus !== 'all') params.set('status', claimStatus)
        const result = await apiRequest<Claim[]>(`/admin/reward-claims?${params}`, {}, token)
        setClaims(result)
      } else if (tab === 'deliveries') {
        const params = new URLSearchParams({ limit: '100', status: deliveryStatus })
        const result = await apiRequest<Delivery[]>(`/admin/reward-claims/deliveries?${params}`, {}, token)
        setDeliveries(result)
      } else if (tab === 'referrals') {
        const params = new URLSearchParams({ limit: '100' })
        if (referralStatus !== 'all') params.set('status', referralStatus)
        if (referralCampaignId !== 'all') params.set('campaign_id', referralCampaignId)
        const [campaignResult, progressResult] = await Promise.all([
          apiRequest<Campaign[]>('/admin/campaigns?limit=100', {}, token),
          apiRequest<ReferralProgress[]>(`/admin/reward-claims/referrals?${params}`, {}, token),
        ])
        setCampaigns(campaignResult)
        setReferrals(progressResult)
      } else {
        const params = new URLSearchParams({ limit: '100' })
        if (milestoneCampaignId !== 'all') params.set('campaign_id', milestoneCampaignId)
        if (milestoneActive !== 'all') params.set('is_active', milestoneActive)
        const [campaignResult, progressResult] = await Promise.all([
          apiRequest<Campaign[]>('/admin/campaigns?limit=100', {}, token),
          apiRequest<MilestoneProgress[]>(`/admin/reward-claims/milestones?${params}`, {}, token),
        ])
        setCampaigns(campaignResult)
        setMilestones(progressResult)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load rewards data.')
    } finally {
      setLoading(false)
    }
  }, [
    token,
    tab,
    claimStatus,
    deliveryStatus,
    referralStatus,
    referralCampaignId,
    milestoneCampaignId,
    milestoneActive,
  ])

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void loadData()
    }, 0)

    return () => window.clearTimeout(timer)
  }, [loadData, reload])

  useEffect(() => {
    if (!selectedGiftCampaign || !token) return

    const term = customerSearch.trim()
    if (term.length < 2) return

    let active = true
    const timer = window.setTimeout(async () => {
      try {
        const params = new URLSearchParams({ search: term, limit: '30' })
        const result = await apiRequest<Customer[]>(`/admin/customers?${params}`, {}, token)
        if (active) setCustomers(result)
      } catch (err) {
        if (active) {
          setError(err instanceof Error ? err.message : 'Unable to search customers.')
        }
      }
    }, 250)

    return () => {
      active = false
      window.clearTimeout(timer)
    }
  }, [token, selectedGiftCampaign, customerSearch])

  const stats = useMemo(() => ({
    activeCampaigns: campaigns.filter((item) => item.is_active).length,
    totalBudget: campaigns.reduce((sum, item) => sum + Number(item.budget_limit), 0),
    reservedBudget: campaigns.reduce((sum, item) => sum + Number(item.reserved_budget), 0),
    spentBudget: campaigns.reduce((sum, item) => sum + Number(item.spent_budget), 0),
  }), [campaigns])

  function openNewCampaign() {
    setCampaignError('')
    setEditingCampaign(null)
    setCampaignForm({
      ...emptyCampaign,
      starts_at: new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 16),
    })
    setCampaignModal(true)
  }

  function openEditCampaign(item: Campaign) {
    setCampaignError('')
    setEditingCampaign(item)
    setCampaignForm({
      name: item.name,
      description: item.description ?? '',
      campaign_type: item.campaign_type,
      reward_type: item.reward_type,
      reward_value: item.reward_value,
      currency: item.currency,
      reward_product_id: item.reward_product_id ?? '',
      reward_quantity: String(item.reward_quantity ?? 1),
      max_discount_amount: item.max_discount_amount ?? '',
      minimum_purchase_amount: item.minimum_purchase_amount ?? '',
      minimum_paid_orders: String(item.minimum_paid_orders),
      referrals_required: String(item.referrals_required),
      minimum_qualifying_order_amount: item.minimum_qualifying_order_amount ?? '',
      eligible_product_ids: item.eligible_product_ids ?? [],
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
      ...(editingCampaign ? {} : { campaign_type: form.campaign_type }),
      reward_type: form.reward_type,
      reward_value: form.reward_value,
      currency: form.currency.toUpperCase(),
      minimum_paid_orders: Number(form.minimum_paid_orders),
      referrals_required: Number(form.referrals_required),
      eligible_product_ids: ['referral', 'discount'].includes(form.campaign_type) ? form.eligible_product_ids : [],
      reward_product_id: form.reward_type === 'free_addon' ? form.reward_product_id || null : null,
      reward_quantity: Number(form.reward_quantity),
      max_claims: form.max_claims ? Number(form.max_claims) : null,
      max_winners: form.max_winners ? Number(form.max_winners) : null,
      budget_limit: form.budget_limit,
      starts_at: new Date(form.starts_at).toISOString(),
      ends_at: form.ends_at ? new Date(form.ends_at).toISOString() : null,
      max_discount_amount: form.max_discount_amount || null,
      minimum_purchase_amount: form.minimum_purchase_amount || null,
      minimum_qualifying_order_amount: form.campaign_type === 'referral' ? form.minimum_qualifying_order_amount || null : null,
    }
    return payload
  }

  async function saveCampaign(event: React.FormEvent) {
    event.preventDefault()
    if (!token || saving) return
    setSaving(true)
    setCampaignError('')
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
      setCampaignError(err instanceof Error ? err.message : 'Unable to save campaign.')
    } finally {
      setSaving(false)
    }
  }

  function requestCampaignAction(item: Campaign, action: 'activate' | 'deactivate') {
    setCampaignActionError('')
    setPendingCampaignAction({ item, action })
  }

  async function campaignAction() {
    if (!token || !pendingCampaignAction || campaignActionSaving) return
    const { item, action } = pendingCampaignAction
    setCampaignActionSaving(true)
    setCampaignActionError('')
    setError('')
    try {
      await apiRequest(`/admin/campaigns/${item.id}/${action}`, { method: 'POST' }, token)
      setPendingCampaignAction(null)
      setSuccess(`Campaign ${action}d.`)
      refresh()
    } catch (err) {
      setCampaignActionError(err instanceof Error ? err.message : `Unable to ${action} campaign.`)
    } finally {
      setCampaignActionSaving(false)
    }
  }

  function openGiftAssignment(item: Campaign) {
    setSelectedGiftCampaign(item)
    setCustomerSearch('')
    setCustomers([])
    setSelectedCustomer(null)
    setError('')
    setSuccess('')
  }

  async function assignPersonalGift() {
    if (!token || !selectedGiftCampaign || !selectedCustomer || assignmentSaving) return

    setAssignmentSaving(true)
    setError('')
    setSuccess('')
    try {
      await apiRequest(
        `/admin/reward-claims/personal-gifts/${selectedGiftCampaign.id}/assign`,
        {
          method: 'POST',
          body: JSON.stringify({ customer_id: selectedCustomer.id }),
        },
        token,
      )
      setSuccess(
        selectedGiftCampaign.reward_type === 'store_credit'
          ? 'Personal store credit assigned and posted to the customer wallet.'
          : 'Personal gift assigned. A delivery task has been created.',
      )
      setSelectedGiftCampaign(null)
      setSelectedCustomer(null)
      setCustomerSearch('')
      setCustomers([])
      refresh()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to assign personal gift.')
    } finally {
      setAssignmentSaving(false)
    }
  }

  function openDelivery(item: Delivery) {
    setSelectedDelivery(item)
    setDeliveryReference('')
    setDeliveryNotes('')
    setDeliveryDetails({})
    setError('')
    setSuccess('')
  }

  async function confirmDelivery(event: React.FormEvent) {
    event.preventDefault()
    if (!token || !selectedDelivery || deliverySaving) return

    const hasReferenceOrNotes = Boolean(deliveryReference.trim() || deliveryNotes.trim())
    if (!hasReferenceOrNotes) {
      setError('Enter a delivery reference or delivery note before confirming.')
      return
    }

    const missingField = selectedDelivery.product_input_fields_snapshot.find(
      (field) => field.required !== false && !deliveryDetails[field.key]?.trim(),
    )
    if (missingField) {
      setError(`${missingField.label || missingField.key} is required.`)
      return
    }

    setDeliverySaving(true)
    setError('')
    setSuccess('')
    try {
      await apiRequest(
        `/admin/reward-claims/${selectedDelivery.claim_id}/confirm-delivery`,
        {
          method: 'POST',
          body: JSON.stringify({
            delivery_reference: deliveryReference.trim() || null,
            delivery_notes: deliveryNotes.trim() || null,
            delivery_details: deliveryDetails,
          }),
        },
        token,
      )
      setSuccess('Reward delivery confirmed.')
      setSelectedDelivery(null)
      setDeliveryReference('')
      setDeliveryNotes('')
      setDeliveryDetails({})
      refresh()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to confirm reward delivery.')
    } finally {
      setDeliverySaving(false)
    }
  }

  const tabs: { id: Tab; title: string }[] = [
    { id: 'campaigns', title: 'Campaigns' },
    { id: 'claims', title: 'Reward claims' },
    { id: 'deliveries', title: 'Deliveries' },
    { id: 'referrals', title: 'Referral progress' },
    { id: 'milestones', title: 'Milestone progress' },
  ]

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <h2 className="text-2xl font-extrabold text-brand-dark">Rewards Management</h2>
          <p className="mt-1 text-sm text-slate-500">
            Manage campaigns and reward claims.
          </p>
        </div>
        {tab === 'campaigns' && (
          <button onClick={openNewCampaign} className="rounded-lg bg-brand px-4 py-2.5 text-sm font-semibold text-white hover:opacity-90">
            + Create campaign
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
          <section className="rounded-xl border border-slate-200 bg-white p-5">
            <div className="mb-4">
              <h3 className="font-bold text-brand-dark">Personal gifts</h3>
              <p className="mt-1 text-xs text-slate-500">
                Assign an active personal gift campaign directly to a customer.
              </p>
            </div>
            {campaigns.filter((item) => item.campaign_type === 'personal_gift' && item.is_active && (!item.ends_at || new Date(item.ends_at).getTime() > currentTime)).length === 0 ? (
              <p className="text-sm text-slate-500">
                No active personal gift campaigns. Create and activate one to assign gifts.
              </p>
            ) : (
              <div className="grid grid-cols-1 gap-3">
                {campaigns
                  .filter((item) => item.campaign_type === 'personal_gift' && item.is_active && (!item.ends_at || new Date(item.ends_at).getTime() > currentTime))
                  .map((item) => (
                    <div key={item.id} className="flex items-center justify-between gap-4 rounded-lg border border-slate-200 p-4">
                      <div>
                        <p className="font-semibold text-brand-dark">{item.name}</p>
                        <p className="mt-1 text-xs text-slate-500">
                          {label(item.reward_type)}
                          {['free_addon', 'physical_gift'].includes(item.reward_type)
                            ? ` · ${products.find((product) => product.id === item.reward_product_id)?.name ?? 'Product'} × ${item.reward_quantity}`
                            : ` · ${money(item.reward_value, item.currency)}`}
                        </p>
                        <p className="mt-1 text-xs text-slate-400">
                          Assignment cost: {money(item.reward_cost, item.currency)}
                        </p>
                      </div>
                      <button
                        onClick={() => openGiftAssignment(item)}
                        className="shrink-0 rounded-lg bg-brand px-3 py-2 text-xs font-semibold text-white hover:opacity-90"
                      >
                        Assign to customer
                      </button>
                    </div>
                  ))}
              </div>
            )}
          </section>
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
                            <button onClick={() => requestCampaignAction(item, item.is_active ? 'deactivate' : 'activate')} className="rounded-md border border-slate-200 px-2.5 py-1.5 text-xs font-semibold hover:bg-slate-100">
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

      {tab === 'claims' && (
        <>
          <div className="flex flex-col gap-3 sm:flex-row">
            <select
              value={claimStatus}
              onChange={(event) => setClaimStatus(event.target.value)}
              className={`${inputClass} mt-0 sm:max-w-xs`}
            >
              <option value="all">All statuses</option>
              {[
                'reserved', 'late_reserved', 'approved', 'awarded',
                'redeemed', 'late_redeemed', 'fulfilled', 'rejected',
                'cancelled', 'expired',
              ].map((value) => (
                <option key={value} value={value}>{label(value)}</option>
              ))}
            </select>
            <button onClick={refresh} className="rounded-lg border border-slate-300 px-4 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50">
              Refresh
            </button>
          </div>
          <div className="overflow-hidden rounded-xl border border-slate-200 bg-white">
            {loading ? <div className="p-10 text-center text-sm text-slate-500">Loading reward claims...</div> :
              claims.length === 0 ? <div className="p-10 text-center text-sm text-slate-500">No reward claims found.</div> :
              <div className="overflow-x-auto">
                <table className="w-full min-w-[900px] text-left text-sm">
                  <thead className="bg-slate-50 text-xs uppercase text-slate-500">
                    <tr>
                      <th className="px-5 py-3">Claim</th>
                      <th className="px-5 py-3">Customer</th>
                      <th className="px-5 py-3">Campaign</th>
                      <th className="px-5 py-3">Reward cost</th>
                      <th className="px-5 py-3">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {claims.map((item) => (
                      <tr key={item.id} className="hover:bg-slate-50">
                        <td className="px-5 py-4">
                          <p className="font-semibold text-brand-dark">{item.id.slice(0, 8)}</p>
                          <p className="mt-1 text-xs text-slate-400">{dateTime(item.claimed_at)}</p>
                        </td>
                        <td className="px-5 py-4">
                          <p className="font-semibold text-slate-700">{item.customer_full_name || 'Unknown customer'}</p>
                          {item.customer_telegram_username && (
                            <p className="mt-1 text-xs text-slate-500">@{item.customer_telegram_username}</p>
                          )}
                          <p className="mt-1 text-xs text-slate-400">
                            {item.customer_phone || (item.customer_telegram_id ? `Telegram ID: ${item.customer_telegram_id}` : item.customer_id.slice(0, 12))}
                          </p>
                        </td>
                        <td className="px-5 py-4">
                          <p className="font-semibold text-slate-700">{item.campaign_name}</p>
                          <p className="mt-1 text-xs text-slate-500">{label(item.campaign_type)} · {label(item.reward_type)}</p>
                        </td>
                        <td className="px-5 py-4 text-slate-600">
                          <p>{money(item.actual_cost || item.reserved_cost)}</p>
                          <p className="mt-1 text-xs text-slate-400">Reserved {money(item.reserved_cost)}</p>
                        </td>
                        <td className="px-5 py-4">
                          <Badge active={['awarded', 'fulfilled', 'redeemed', 'late_redeemed'].includes(item.status)}>
                            {label(item.status)}
                          </Badge>
                          <p className="mt-1 max-w-xs text-xs text-slate-500">
                            {claimStatusMessage(item)}
                          </p>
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

      {tab === 'deliveries' && (
        <>
          <div className="flex flex-col gap-3 sm:flex-row">
            <select
              value={deliveryStatus}
              onChange={(event) => setDeliveryStatus(event.target.value)}
              className={`${inputClass} mt-0 sm:max-w-xs`}
            >
              <option value="pending">Pending delivery</option>
              <option value="delivered">Delivered</option>
              <option value="cancelled">Cancelled</option>
            </select>
            <button
              onClick={refresh}
              className="rounded-lg border border-slate-300 px-4 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50"
            >
              Refresh
            </button>
          </div>
          <div className="overflow-hidden rounded-xl border border-slate-200 bg-white">
            {loading ? <div className="p-10 text-center text-sm text-slate-500">Loading delivery tasks...</div> :
              deliveries.length === 0 ? <div className="p-10 text-center text-sm text-slate-500">No delivery tasks found.</div> :
              <div className="overflow-x-auto">
                <table className="w-full min-w-[850px] text-left text-sm">
                  <thead className="bg-slate-50 text-xs uppercase text-slate-500">
                    <tr>
                      <th className="px-5 py-3">Reward</th>
                      <th className="px-5 py-3">Customer</th>
                      <th className="px-5 py-3">Quantity</th>
                      <th className="px-5 py-3">Created</th>
                      <th className="px-5 py-3">Status</th>
                      <th className="px-5 py-3 text-right">Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {deliveries.map((item) => {
                      const customer = item.customer_snapshot
                      const customerName = String(customer.full_name ?? 'Unknown customer')
                      const username = customer.telegram_username == null ? '' : String(customer.telegram_username)
                      const phone = customer.phone == null ? '' : String(customer.phone)
                      return (
                        <tr key={item.id} className="hover:bg-slate-50">
                          <td className="px-5 py-4">
                            <p className="font-semibold text-brand-dark">{item.product_name_snapshot}</p>
                            <p className="mt-1 text-xs text-slate-400">Claim {item.claim_id.slice(0, 8)}</p>
                          </td>
                          <td className="px-5 py-4">
                            <p className="font-semibold text-slate-700">{customerName}</p>
                            {username.length > 0 && <p className="mt-1 text-xs text-slate-500">@{username}</p>}
                            {phone.length > 0 && <p className="mt-1 text-xs text-slate-400">{phone}</p>}
                          </td>
                          <td className="px-5 py-4 text-slate-600">{item.quantity}</td>
                          <td className="px-5 py-4 text-xs text-slate-500">{dateTime(item.created_at)}</td>
                          <td className="px-5 py-4">
                            <Badge active={item.status === 'delivered'}>{label(item.status)}</Badge>
                          </td>
                          <td className="px-5 py-4 text-right">
                            {item.status === 'pending' ? (
                              <button
                                onClick={() => openDelivery(item)}
                                className="rounded-md bg-brand px-3 py-1.5 text-xs font-semibold text-white hover:opacity-90"
                              >
                                Complete delivery
                              </button>
                            ) : (
                              <span className="text-xs text-slate-400">
                                {item.delivery_reference || item.delivery_notes || 'No further action'}
                              </span>
                            )}
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            }
          </div>
        </>
      )}

      {tab === 'referrals' && (
        <>
          <div className="flex flex-col gap-3 sm:flex-row">
            <select
              aria-label="Referral campaign"
              value={referralCampaignId}
              onChange={(event) => setReferralCampaignId(event.target.value)}
              className={`${inputClass} mt-0 sm:max-w-xs`}
            >
              <option value="all">All referral campaigns</option>
              {campaigns.filter((item) => item.campaign_type === 'referral').map((item) => (
                <option key={item.id} value={item.id}>{item.name}</option>
              ))}
            </select>
            <select
              aria-label="Referral status"
              value={referralStatus}
              onChange={(event) => setReferralStatus(event.target.value)}
              className={`${inputClass} mt-0 sm:max-w-xs`}
            >
              <option value="all">All statuses</option>
              {['pending', 'qualified', 'rewarded', 'rejected'].map((value) => (
                <option key={value} value={value}>{label(value)}</option>
              ))}
            </select>
            <button onClick={refresh} className="rounded-lg border border-slate-300 px-4 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50">
              Refresh
            </button>
          </div>
          <p className="text-xs text-slate-500">
            Each row represents one referred customer. The progress count is the referrer’s total qualified referrals in that campaign.
          </p>
          <div className="overflow-hidden rounded-xl border border-slate-200 bg-white">
            {loading ? <div className="p-10 text-center text-sm text-slate-500">Loading referral progress...</div> :
              referrals.length === 0 ? <div className="p-10 text-center text-sm text-slate-500">No referral progress found.</div> :
              <div className="overflow-x-auto">
                <table className="w-full min-w-[1050px] text-left text-sm">
                  <thead className="bg-slate-50 text-xs uppercase text-slate-500">
                    <tr>
                      <th className="px-5 py-3">Campaign</th>
                      <th className="px-5 py-3">Referrer</th>
                      <th className="px-5 py-3">Referred customer</th>
                      <th className="px-5 py-3">Campaign progress</th>
                      <th className="px-5 py-3">Referral status</th>
                      <th className="px-5 py-3">Reward claim</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {referrals.map((item) => {
                      const progress = Math.min(
                        100,
                        (item.referrer_qualified_count / Math.max(1, item.referrals_required)) * 100,
                      )
                      return (
                        <tr key={item.id} className="hover:bg-slate-50">
                          <td className="px-5 py-4">
                            <p className="font-semibold text-slate-700">{item.campaign_name}</p>
                            <p className="mt-1 text-xs text-slate-400">Requires {item.referrals_required} qualified referrals</p>
                          </td>
                          <td className="px-5 py-4">
                            <p className="font-semibold text-slate-700">{item.referrer_full_name}</p>
                            {item.referrer_telegram_username && <p className="mt-1 text-xs text-slate-500">@{item.referrer_telegram_username}</p>}
                            <p className="mt-1 text-xs text-slate-400">{item.referrer_phone || (item.referrer_telegram_id ? `Telegram ID: ${item.referrer_telegram_id}` : item.referrer_customer_id.slice(0, 12))}</p>
                          </td>
                          <td className="px-5 py-4">
                            <p className="font-semibold text-slate-700">{item.referred_full_name}</p>
                            {item.referred_telegram_username && <p className="mt-1 text-xs text-slate-500">@{item.referred_telegram_username}</p>}
                            <p className="mt-1 text-xs text-slate-400">{item.referred_phone || (item.referred_telegram_id ? `Telegram ID: ${item.referred_telegram_id}` : item.referred_customer_id.slice(0, 12))}</p>
                          </td>
                          <td className="px-5 py-4">
                            <p className="font-semibold text-slate-700">{item.referrer_qualified_count} / {item.referrals_required}</p>
                            <div className="mt-2 h-2 w-32 overflow-hidden rounded-full bg-slate-100">
                              <div className="h-full rounded-full bg-brand" style={{ width: `${progress}%` }} />
                            </div>
                          </td>
                          <td className="px-5 py-4">
                            <Badge active={['qualified', 'rewarded'].includes(item.referral_status)}>{label(item.referral_status)}</Badge>
                            <p className="mt-1 text-xs text-slate-400">{item.qualified_at ? `Qualified ${dateTime(item.qualified_at)}` : `Joined ${dateTime(item.created_at)}`}</p>
                          </td>
                          <td className="px-5 py-4">
                            {item.reward_claim ? (
                              <>
                                <Badge active={['awarded', 'fulfilled', 'redeemed'].includes(item.reward_claim.status)}>{label(item.reward_claim.status)}</Badge>
                                <p className="mt-1 text-xs text-slate-500">{money(item.reward_claim.actual_cost || item.reward_claim.reserved_cost)}</p>
                              </>
                            ) : <span className="text-xs text-slate-400">No claim</span>}
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            }
          </div>
        </>
      )}

      {tab === 'milestones' && (
        <>
          <div className="flex flex-col gap-3 sm:flex-row">
            <select
              aria-label="Milestone campaign"
              value={milestoneCampaignId}
              onChange={(event) => setMilestoneCampaignId(event.target.value)}
              className={`${inputClass} mt-0 sm:max-w-xs`}
            >
              <option value="all">All milestone campaigns</option>
              {campaigns.filter((item) => item.campaign_type === 'milestone').map((item) => (
                <option key={item.id} value={item.id}>{item.name}</option>
              ))}
            </select>
            <select
              aria-label="Milestone campaign activity"
              value={milestoneActive}
              onChange={(event) => setMilestoneActive(event.target.value)}
              className={`${inputClass} mt-0 sm:max-w-xs`}
            >
              <option value="all">All campaign states</option>
              <option value="true">Active campaigns</option>
              <option value="false">Inactive campaigns</option>
            </select>
            <button onClick={refresh} className="rounded-lg border border-slate-300 px-4 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50">
              Refresh
            </button>
          </div>
          <p className="text-xs text-slate-500">
            Only customers with at least one qualifying completed order are returned by this report. Customers with zero qualifying orders are not listed.
          </p>
          <div className="overflow-hidden rounded-xl border border-slate-200 bg-white">
            {loading ? <div className="p-10 text-center text-sm text-slate-500">Loading milestone progress...</div> :
              milestones.length === 0 ? <div className="p-10 text-center text-sm text-slate-500">No milestone progress found.</div> :
              <div className="overflow-x-auto">
                <table className="w-full min-w-[1050px] text-left text-sm">
                  <thead className="bg-slate-50 text-xs uppercase text-slate-500">
                    <tr>
                      <th className="px-5 py-3">Campaign</th>
                      <th className="px-5 py-3">Customer</th>
                      <th className="px-5 py-3">Paid-order progress</th>
                      <th className="px-5 py-3">Allocation</th>
                      <th className="px-5 py-3">Qualification</th>
                      <th className="px-5 py-3">Reward claim</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {milestones.map((item) => {
                      const progress = Math.min(
                        100,
                        (item.completed_order_count / Math.max(1, item.minimum_paid_orders)) * 100,
                      )
                      return (
                        <tr key={`${item.campaign_id}-${item.customer_id}`} className="hover:bg-slate-50">
                          <td className="px-5 py-4">
                            <p className="font-semibold text-slate-700">{item.campaign_name}</p>
                            <Badge active={item.is_active}>{item.is_active ? 'Active' : 'Inactive'}</Badge>
                            <p className="mt-2 text-xs text-slate-400">Budget {money(item.budget_limit, item.currency)}</p>
                            <p className="mt-1 text-xs text-slate-400">Reserved {money(item.reserved_budget, item.currency)} · Spent {money(item.spent_budget, item.currency)}</p>
                          </td>
                          <td className="px-5 py-4">
                            <p className="font-semibold text-slate-700">{item.customer_full_name}</p>
                            {item.customer_telegram_username && <p className="mt-1 text-xs text-slate-500">@{item.customer_telegram_username}</p>}
                            <p className="mt-1 text-xs text-slate-400">{item.customer_phone || (item.customer_telegram_id ? `Telegram ID: ${item.customer_telegram_id}` : item.customer_id.slice(0, 12))}</p>
                          </td>
                          <td className="px-5 py-4">
                            <p className="font-semibold text-slate-700">{item.completed_order_count} / {item.minimum_paid_orders} orders</p>
                            <div className="mt-2 h-2 w-32 overflow-hidden rounded-full bg-slate-100">
                              <div className="h-full rounded-full bg-brand" style={{ width: `${progress}%` }} />
                            </div>
                          </td>
                          <td className="px-5 py-4">
                            <Badge active={item.allocation_status === 'allocated'}>{label(item.allocation_status)}</Badge>
                          </td>
                          <td className="px-5 py-4 text-xs text-slate-500">
                            {item.qualified_at ? dateTime(item.qualified_at) : 'Not yet qualified'}
                            {item.qualifying_order_id && <p className="mt-1 text-slate-400">Order {item.qualifying_order_id.slice(0, 8)}</p>}
                          </td>
                          <td className="px-5 py-4">
                            {item.reward_claim ? (
                              <>
                                <Badge active={['awarded', 'fulfilled', 'redeemed'].includes(item.reward_claim.status)}>{label(item.reward_claim.status)}</Badge>
                                <p className="mt-1 text-xs text-slate-500">{money(item.reward_claim.actual_cost || item.reward_claim.reserved_cost, item.currency)}</p>
                              </>
                            ) : <span className="text-xs text-slate-400">No claim</span>}
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            }
          </div>
        </>
      )}

      {selectedGiftCampaign && (
        <Modal
          title="Assign personal gift"
          onClose={() => {
            setSelectedGiftCampaign(null)
            setSelectedCustomer(null)
            setCustomerSearch('')
            setCustomers([])
          }}
        >
          <div className="space-y-4">
            <div className="rounded-lg bg-slate-50 p-3">
              <p className="font-semibold text-slate-800">{selectedGiftCampaign.name}</p>
              <p className="mt-1 text-sm text-slate-600">
                {label(selectedGiftCampaign.reward_type)}
                {selectedGiftCampaign.reward_product_id
                  ? ` · ${products.find((item) => item.id === selectedGiftCampaign.reward_product_id)?.name || 'Reward product'}`
                  : ` · ${money(selectedGiftCampaign.reward_value)}`}
              </p>
              <p className="mt-1 text-xs text-slate-500">
                Assignment cost: {money(selectedGiftCampaign.reward_cost)}
              </p>
            </div>

            <div>
              <label className={labelClass}>Find customer</label>
              <input
                type="search"
                value={customerSearch}
                onChange={(event) => {
                  const value = event.target.value
                  setCustomerSearch(value)
                  setSelectedCustomer(null)
                  if (value.trim().length < 2) setCustomers([])
                }}
                placeholder="Search by name, username, phone or Telegram ID"
                className={inputClass}
              />
              <p className="mt-1 text-xs text-slate-500">
                Enter at least 2 characters to search customers.
              </p>
            </div>

            {customerSearch.trim().length >= 2 && (
              <div className="max-h-64 space-y-2 overflow-y-auto rounded-lg border border-slate-200 p-2">
                {customers.length === 0 ? (
                  <p className="p-3 text-center text-sm text-slate-500">
                    No matching customers found.
                  </p>
                ) : customers.map((customer) => (
                  <button
                    key={customer.id}
                    type="button"
                    disabled={customer.is_blocked}
                    onClick={() => setSelectedCustomer(customer)}
                    className={`w-full rounded-lg border p-3 text-left ${
                      selectedCustomer?.id === customer.id
                        ? 'border-brand bg-brand/5'
                        : 'border-slate-200 hover:bg-slate-50'
                    } disabled:cursor-not-allowed disabled:opacity-50`}
                  >
                    <span className="flex items-center justify-between gap-2">
                      <span className="font-semibold text-slate-800">{customer.full_name}</span>
                      {customer.is_blocked && (
                        <span className="text-xs font-semibold text-red-600">Blocked</span>
                      )}
                    </span>
                    <span className="mt-1 block text-xs text-slate-500">
                      {customer.telegram_username ? `@${customer.telegram_username}` : 'No username'}
                      {customer.telegram_id ? ` · Telegram ${customer.telegram_id}` : ''}
                      {customer.phone ? ` · ${customer.phone}` : ''}
                    </span>
                  </button>
                ))}
              </div>
            )}

            {selectedCustomer && (
              <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm">
                <p className="font-semibold text-emerald-800">Selected customer</p>
                <p className="mt-1 text-emerald-700">{selectedCustomer.full_name}</p>
              </div>
            )}

            {error && (
              <div className="rounded-lg bg-red-50 p-3 text-sm text-red-700">{error}</div>
            )}

            <div className="flex justify-end gap-2 border-t border-slate-100 pt-4">
              <button
                type="button"
                onClick={() => {
                  setSelectedGiftCampaign(null)
                  setSelectedCustomer(null)
                  setCustomerSearch('')
                  setCustomers([])
                }}
                className="rounded-lg border border-slate-300 px-4 py-2 text-sm"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={!selectedCustomer || assignmentSaving}
                onClick={() => void assignPersonalGift()}
                className="rounded-lg bg-brand px-4 py-2 text-sm font-semibold text-white disabled:opacity-50"
              >
                {assignmentSaving ? 'Assigning...' : 'Assign gift'}
              </button>
            </div>
          </div>
        </Modal>
      )}

      {selectedDelivery && (
        <Modal
          title="Confirm reward delivery"
          onClose={() => {
            setSelectedDelivery(null)
            setDeliveryReference('')
            setDeliveryNotes('')
            setDeliveryDetails({})
          }}
        >
          <form onSubmit={(event) => void confirmDelivery(event)} className="space-y-4">
            <div className="rounded-lg bg-slate-50 p-3">
              <p className="font-semibold text-slate-800">{selectedDelivery.product_name_snapshot}</p>
              <p className="mt-1 text-sm text-slate-600">Quantity: {selectedDelivery.quantity}</p>
              <p className="mt-1 text-xs text-slate-500">
                Customer: {String(selectedDelivery.customer_snapshot.full_name ?? 'Unknown customer')}
              </p>
            </div>

            {selectedDelivery.product_input_fields_snapshot.map((field) => (
              <div key={field.key}>
                <label className={labelClass}>
                  {field.label}{field.required !== false ? ' *' : ' (optional)'}
                </label>
                <input
                  type={field.type === 'number' ? 'number' : 'text'}
                  required={field.required !== false}
                  value={deliveryDetails[field.key] ?? ''}
                  onChange={(event) => setDeliveryDetails((current) => ({
                    ...current,
                    [field.key]: event.target.value,
                  }))}
                  className={inputClass}
                />
              </div>
            ))}

            <div>
              <label className={labelClass}>Delivery reference</label>
              <input
                maxLength={255}
                value={deliveryReference}
                onChange={(event) => setDeliveryReference(event.target.value)}
                placeholder="Tracking number or handover reference"
                className={inputClass}
              />
            </div>

            <div>
              <label className={labelClass}>Delivery notes</label>
              <textarea
                rows={3}
                maxLength={2000}
                value={deliveryNotes}
                onChange={(event) => setDeliveryNotes(event.target.value)}
                placeholder="Record how and when the reward was delivered"
                className={inputClass}
              />
              <p className="mt-1 text-xs text-slate-500">
                Provide a delivery reference or delivery notes to confirm completion.
              </p>
            </div>

            {error && (
              <div className="rounded-lg bg-red-50 p-3 text-sm text-red-700">{error}</div>
            )}

            <div className="flex justify-end gap-2 border-t border-slate-100 pt-4">
              <button
                type="button"
                onClick={() => {
                  setSelectedDelivery(null)
                  setDeliveryReference('')
                  setDeliveryNotes('')
                  setDeliveryDetails({})
                }}
                className="rounded-lg border border-slate-300 px-4 py-2 text-sm"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={deliverySaving || (!deliveryReference.trim() && !deliveryNotes.trim())}
                className="rounded-lg bg-brand px-4 py-2 text-sm font-semibold text-white disabled:opacity-50"
              >
                {deliverySaving ? 'Saving...' : 'Confirm delivery'}
              </button>
            </div>
          </form>
        </Modal>
      )}

      {pendingCampaignAction && (
        <Modal
          title={`${pendingCampaignAction.action === 'activate' ? 'Activate' : 'Deactivate'} campaign`}
          onClose={() => {
            if (!campaignActionSaving) setPendingCampaignAction(null)
          }}
        >
          <div className="space-y-4">
            <p className="text-sm text-slate-700">
              Are you sure you want to {pendingCampaignAction.action} "{pendingCampaignAction.item.name}"?
            </p>
            {campaignActionError && (
              <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">
                {campaignActionError}
              </div>
            )}
            <div className="flex justify-end gap-2 border-t border-slate-100 pt-4">
              <button
                type="button"
                disabled={campaignActionSaving}
                onClick={() => setPendingCampaignAction(null)}
                className="rounded-lg border border-slate-300 px-4 py-2 text-sm disabled:opacity-50"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={campaignActionSaving}
                onClick={() => void campaignAction()}
                className="rounded-lg bg-brand px-4 py-2 text-sm font-semibold text-white disabled:opacity-50"
              >
                {campaignActionSaving ? 'Please wait...' : `Confirm ${pendingCampaignAction.action}`}
              </button>
            </div>
          </div>
        </Modal>
      )}

      {campaignModal && (
        <Modal title={editingCampaign ? 'Edit campaign' : 'Create campaign'} onClose={() => setCampaignModal(false)}>
          <form onSubmit={(event) => void saveCampaign(event)} className="space-y-4">
            {campaignError && (
              <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">
                {campaignError}
              </div>
            )}
            <div><label className={labelClass}>Campaign name *</label><input required maxLength={150} value={campaignForm.name} onChange={(event) => setCampaignForm({ ...campaignForm, name: event.target.value })} className={inputClass} /></div>
            <div><label className={labelClass}>Description</label><textarea rows={2} value={campaignForm.description} onChange={(event) => setCampaignForm({ ...campaignForm, description: event.target.value })} className={inputClass} /></div>
            <div className="grid gap-3 sm:grid-cols-2">
              <div><label className={labelClass}>Campaign type *</label><select disabled={!!editingCampaign} value={campaignForm.campaign_type} onChange={(event) => {
                const campaign_type = event.target.value as CampaignType
                setCampaignForm({
                  ...campaignForm,
                  campaign_type,
                  reward_type: campaign_type === 'discount' ? 'fixed_amount' : 'store_credit',
                  minimum_paid_orders: campaign_type === 'milestone'
                    ? String(Math.max(1, Number(campaignForm.minimum_paid_orders)))
                    : campaignForm.minimum_paid_orders,
                })
              }} className={inputClass}>{campaignTypes.map((item) => <option key={item} value={item}>{label(item)}</option>)}</select></div>
              <div><label className={labelClass}>Reward type *</label><select value={campaignForm.reward_type} onChange={(event) => setCampaignForm({ ...campaignForm, reward_type: event.target.value as RewardType })} className={inputClass}>{rewardTypes.filter((item) => campaignForm.campaign_type === 'discount' ? ['percentage', 'fixed_amount'].includes(item) : item !== 'percentage' && item !== 'fixed_amount').map((item) => <option key={item} value={item}>{label(item)}</option>)}</select></div>
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <div><label className={labelClass}>Reward value *</label><input required type="number" min="0" step="0.01" value={campaignForm.reward_value} onChange={(event) => setCampaignForm({ ...campaignForm, reward_value: event.target.value })} className={inputClass} /></div>
              <div><label className={labelClass}>Currency</label><input required minLength={3} maxLength={3} value={campaignForm.currency} onChange={(event) => setCampaignForm({ ...campaignForm, currency: event.target.value })} className={inputClass} /></div>
            </div>
            {campaignForm.reward_type === 'free_addon' && (
              <div className="grid gap-3 sm:grid-cols-2">
                <div>
                  <label className={labelClass}>Reward product *</label>
                  <select
                    required
                    value={campaignForm.reward_product_id}
                    onChange={(event) => setCampaignForm({ ...campaignForm, reward_product_id: event.target.value })}
                    className={inputClass}
                  >
                    <option value="">Select an active product</option>
                    {products.filter((item) => item.is_active).map((item) => (
                      <option key={item.id} value={item.id}>
                        {item.name} ? acquisition cost: {item.cost_price === null ? 'not set' : `${item.cost_price} ETB`}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className={labelClass}>Reward quantity *</label>
                  <input
                    required
                    type="number"
                    min="1"
                    step="1"
                    value={campaignForm.reward_quantity}
                    onChange={(event) => setCampaignForm({ ...campaignForm, reward_quantity: event.target.value })}
                    className={inputClass}
                  />
                </div>
              </div>
            )}
            {campaignForm.campaign_type === 'discount' && (
              <div className="grid gap-3 sm:grid-cols-2">
                {campaignForm.reward_type === 'percentage' && <div><label className={labelClass}>Maximum discount amount *</label><input required type="number" min="0.01" step="0.01" value={campaignForm.max_discount_amount} onChange={(event) => setCampaignForm({ ...campaignForm, max_discount_amount: event.target.value })} className={inputClass} /></div>}
                <div><label className={labelClass}>Minimum purchase amount</label><input type="number" min="0" step="0.01" value={campaignForm.minimum_purchase_amount} onChange={(event) => setCampaignForm({ ...campaignForm, minimum_purchase_amount: event.target.value })} className={inputClass} /></div>
              </div>
            )}
            {['referral', 'milestone'].includes(campaignForm.campaign_type) && (
              <div className="grid gap-3 sm:grid-cols-2">
                <div>
                  <label className={labelClass}>Maximum winners *</label>
                  <input
                    required
                    type="number"
                    min="1"
                    value={campaignForm.max_winners}
                    onChange={(event) => setCampaignForm({ ...campaignForm, max_winners: event.target.value })}
                    className={inputClass}
                  />
                </div>
                {campaignForm.campaign_type === 'milestone' && (
                  <div>
                    <label className={labelClass}>Minimum paid orders *</label>
                    <input
                      required
                      type="number"
                      min="1"
                      step="1"
                      value={campaignForm.minimum_paid_orders}
                      onChange={(event) => setCampaignForm({ ...campaignForm, minimum_paid_orders: event.target.value })}
                      className={inputClass}
                    />
                  </div>
                )}
              </div>
            )}
            {campaignForm.campaign_type === 'referral' && (
              <>
                <div><label className={labelClass}>Successful referrals required</label><input required type="number" min="1" value={campaignForm.referrals_required} onChange={(event) => setCampaignForm({ ...campaignForm, referrals_required: event.target.value })} className={inputClass} /></div>
                <div>
                  <label className={labelClass}>Minimum qualifying order amount</label>
                  <input
                    type="number"
                    min="0"
                    step="0.01"
                    value={campaignForm.minimum_qualifying_order_amount}
                    onChange={(event) => setCampaignForm({
                      ...campaignForm,
                      minimum_qualifying_order_amount: event.target.value,
                    })}
                    className={inputClass}
                  />
                </div>
                <div>
                  <label className={labelClass}>Eligible products (required before activation)</label>
                  <div className="mt-2 grid gap-2 rounded-lg border border-slate-200 p-3 sm:grid-cols-2">
                    {products.filter((item) => item.is_active).map((item) => (
                      <label key={item.id} className="flex items-center gap-2 text-sm text-slate-700">
                        <input
                          type="checkbox"
                          checked={campaignForm.eligible_product_ids.includes(item.id)}
                          onChange={(event) => setCampaignForm((current) => ({
                            ...current,
                            eligible_product_ids: event.target.checked
                              ? [...current.eligible_product_ids, item.id]
                              : current.eligible_product_ids.filter((id) => id !== item.id),
                          }))}
                        />
                        {item.name}
                      </label>
                    ))}
                    {products.filter((item) => item.is_active).length === 0 && (
                      <p className="text-xs text-amber-700">
                        Create active products before activating a referral campaign.
                      </p>
                    )}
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
              <div>
                <label className={labelClass}>
                  Ends at {campaignForm.campaign_type === 'referral' ? '*' : '(optional)'}
                </label>
                <input
                  required={campaignForm.campaign_type === 'referral'}
                  type="datetime-local"
                  value={campaignForm.ends_at}
                  onChange={(event) => setCampaignForm({ ...campaignForm, ends_at: event.target.value })}
                  className={inputClass}
                />
              </div>
            </div>
            <div className="flex justify-end gap-2 border-t border-slate-100 pt-4">
              <button type="button" onClick={() => setCampaignModal(false)} className="rounded-lg border border-slate-300 px-4 py-2 text-sm">Cancel</button>
              <button disabled={saving} className="rounded-lg bg-brand px-4 py-2 text-sm font-semibold text-white disabled:opacity-50">{saving ? 'Saving...' : 'Save campaign'}</button>
            </div>
          </form>
        </Modal>
      )}


    </div>
  )
}
