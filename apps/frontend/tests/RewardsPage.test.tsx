import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { MemoryRouter } from 'react-router-dom'
import RewardsPage from '../src/pages/RewardsPage'
import { useAuth } from '../src/auth/useAuth'
import { apiRequest } from '../src/api/client'

vi.mock('../src/auth/useAuth', () => ({ useAuth: vi.fn() }))
vi.mock('../src/api/client', () => ({ apiRequest: vi.fn() }))

const personalGiftCampaign = {
  id: 'campaign-gift-1',
  name: 'VIP Appreciation',
  description: 'A gift for selected customers',
  campaign_type: 'personal_gift',
  reward_type: 'physical_gift',
  reward_value: '0',
  reward_cost: '250',
  currency: 'ETB',
  reward_product_id: 'product-1',
  reward_quantity: 1,
  max_discount_amount: null,
  minimum_purchase_amount: null,
  minimum_paid_orders: 0,
  referrals_required: 3,
  minimum_qualifying_order_amount: null,
  eligible_product_ids: [],
  max_claims: null,
  max_winners: null,
  budget_limit: '5000',
  reserved_budget: '0',
  spent_budget: '0',
  starts_at: '2026-01-01T00:00:00Z',
  ends_at: null,
  is_active: true,
}

const customer = {
  id: 'customer-1',
  telegram_id: 123456,
  full_name: 'Test Customer',
  telegram_username: 'test_customer',
  phone: '0911000000',
  is_blocked: false,
}

const pendingDelivery = {
  id: 'delivery-1',
  claim_id: 'claim-1',
  product_id: 'product-1',
  product_name_snapshot: 'Premium Gift',
  product_details_snapshot: {},
  product_input_fields_snapshot: [
    { key: 'serial_number', label: 'Serial number', required: true, type: 'text' },
  ],
  quantity: 1,
  customer_snapshot: {
    full_name: 'Test Customer',
    telegram_username: 'test_customer',
    phone: '0911000000',
  },
  status: 'pending',
  delivery_reference: null,
  delivery_notes: null,
  delivery_details: {},
  created_at: '2026-12-01T10:00:00Z',
}

function setAdmin() {
  vi.mocked(useAuth).mockReturnValue({
    admin: { full_name: 'Test Admin', role: 'admin' },
    logout: vi.fn(),
    token: 'test-token',
    loading: false,
    login: vi.fn(),
  } as unknown as ReturnType<typeof useAuth>)
}

function renderRewardsPage() {
  return render(
    <MemoryRouter>
      <RewardsPage />
    </MemoryRouter>,
  )
}

function mockCampaignData(campaigns = [personalGiftCampaign]) {
  vi.mocked(apiRequest).mockImplementation(async (path) => {
    if (path === '/admin/campaigns?limit=100') return campaigns as never
    if (path === '/admin/products') {
      return [{ id: 'product-1', name: 'Premium Gift', is_active: true }] as never
    }
    if (path.startsWith('/admin/customers?')) return [customer] as never
    return [] as never
  })
}

describe('RewardsPage campaign configuration', () => {
  afterEach(() => {
    cleanup()
    vi.clearAllMocks()
  })

  it('offers three reward types for personal gifts and two for discounts', async () => {
    setAdmin()
    mockCampaignData([])

    renderRewardsPage()

    fireEvent.click(await screen.findByRole('button', { name: /create campaign/i }))

    const dialog = screen.getByRole('heading', { name: 'Create campaign' }).parentElement?.parentElement
    expect(dialog).toBeTruthy()

    const campaignSelects = within(dialog as HTMLElement).getAllByRole('combobox')
    const campaignType = campaignSelects[0]
    const rewardType = campaignSelects[1]

    fireEvent.change(campaignType, { target: { value: 'personal_gift' } })
    expect(within(rewardType).getAllByRole('option')).toHaveLength(3)
    expect(within(rewardType).getByRole('option', { name: 'Store Credit' })).toBeTruthy()
    expect(within(rewardType).getByRole('option', { name: 'Free Addon' })).toBeTruthy()
    expect(within(rewardType).getByRole('option', { name: 'Physical Gift' })).toBeTruthy()

    fireEvent.change(campaignType, { target: { value: 'discount' } })
    expect(within(rewardType).getAllByRole('option')).toHaveLength(2)
    expect(within(rewardType).getByRole('option', { name: 'Fixed Amount' })).toBeTruthy()
    expect(within(rewardType).getByRole('option', { name: 'Percentage' })).toBeTruthy()
  })
})

describe('RewardsPage personal gift assignment', () => {
  afterEach(() => {
    cleanup()
    vi.clearAllMocks()
  })

  it('searches for a customer and assigns the gift to the selected customer', async () => {
    setAdmin()
    mockCampaignData()

    renderRewardsPage()

    fireEvent.click(await screen.findByRole('button', { name: 'Assign to customer' }))

    fireEvent.change(screen.getByPlaceholderText(/search by name/i), {
      target: { value: 'Test Customer' },
    })

    const customerOption = await screen.findByRole('button', { name: /Test Customer.*@test_customer/i })
    fireEvent.click(customerOption)

    fireEvent.click(screen.getByRole('button', { name: 'Assign gift' }))

    await waitFor(() => {
      expect(apiRequest).toHaveBeenCalledWith(
        '/admin/reward-claims/personal-gifts/campaign-gift-1/assign',
        {
          method: 'POST',
          body: JSON.stringify({ customer_id: 'customer-1' }),
        },
        'test-token',
      )
    })

    expect(await screen.findByText(/personal gift assigned/i)).toBeTruthy()
  })
})

describe('RewardsPage delivery confirmation', () => {
  afterEach(() => {
    cleanup()
    vi.clearAllMocks()
  })

  it('submits the delivery reference and required product details', async () => {
    setAdmin()
    mockCampaignData([])

    vi.mocked(apiRequest).mockImplementation(async (path) => {
      if (path === '/admin/campaigns?limit=100') return [] as never
      if (path === '/admin/products') return [] as never
      if (path.startsWith('/admin/reward-claims/deliveries?')) {
        return [pendingDelivery] as never
      }
      return [] as never
    })

    renderRewardsPage()

    fireEvent.click(screen.getByRole('button', { name: 'Deliveries' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Complete delivery' }))

    const dialog = screen.getByRole('heading', { name: 'Confirm reward delivery' }).parentElement?.parentElement
    expect(dialog).toBeTruthy()

    const deliveryTextboxes = within(dialog as HTMLElement).getAllByRole('textbox')
    fireEvent.change(deliveryTextboxes[0], {
      target: { value: 'SN-12345' },
    })
    fireEvent.change(deliveryTextboxes[1], {
      target: { value: 'TRACK-12345' },
    })
    fireEvent.click(within(dialog as HTMLElement).getByRole('button', { name: 'Confirm delivery' }))

    await waitFor(() => {
      expect(apiRequest).toHaveBeenCalledWith(
        '/admin/reward-claims/claim-1/confirm-delivery',
        {
          method: 'POST',
          body: JSON.stringify({
            delivery_reference: 'TRACK-12345',
            delivery_notes: null,
            delivery_details: { serial_number: 'SN-12345' },
          }),
        },
        'test-token',
      )
    })

    expect(await screen.findByText('Reward delivery confirmed.')).toBeTruthy()
  })
})

const referralCampaign = {
  ...personalGiftCampaign,
  id: 'campaign-referral-1',
  name: 'Refer a Friend',
  campaign_type: 'referral',
  referrals_required: 3,
}

const milestoneCampaign = {
  ...personalGiftCampaign,
  id: 'campaign-milestone-1',
  name: 'Order Milestone',
  campaign_type: 'milestone',
  minimum_paid_orders: 5,
}

const referralProgress = {
  id: 'referral-1',
  campaign_id: 'campaign-referral-1',
  campaign_name: 'Refer a Friend',
  referrals_required: 3,
  referral_status: 'qualified',
  created_at: '2026-12-01T10:00:00Z',
  qualified_at: '2026-12-02T10:00:00Z',
  qualifying_order_id: 'order-12345678',
  referrer_customer_id: 'customer-referrer',
  referrer_full_name: 'Referrer Person',
  referrer_telegram_id: 111111,
  referrer_telegram_username: 'referrer',
  referrer_phone: '0911111111',
  referred_customer_id: 'customer-referred',
  referred_full_name: 'Referred Person',
  referred_telegram_id: 222222,
  referred_telegram_username: 'referred',
  referred_phone: '0922222222',
  referrer_qualified_count: 2,
  reward_claim: null,
}

const milestoneProgress = {
  campaign_id: 'campaign-milestone-1',
  campaign_name: 'Order Milestone',
  currency: 'ETB',
  is_active: true,
  minimum_paid_orders: 5,
  budget_limit: '5000',
  reserved_budget: '500',
  spent_budget: '250',
  customer_id: 'customer-milestone',
  customer_full_name: 'Milestone Customer',
  customer_telegram_id: 333333,
  customer_telegram_username: 'milestone_customer',
  customer_phone: '0933333333',
  completed_order_count: 3,
  qualifying_order_id: null,
  qualified_at: null,
  reward_claim: null,
  allocation_status: 'in_progress',
}

describe('RewardsPage referral progress', () => {
  afterEach(() => {
    cleanup()
    vi.clearAllMocks()
  })

  it('shows referrer progress and filters referrals by status', async () => {
    setAdmin()
    vi.mocked(apiRequest).mockImplementation(async (path) => {
      if (path === '/admin/campaigns?limit=100') return [referralCampaign] as never
      if (path.startsWith('/admin/reward-claims/referrals?')) return [referralProgress] as never
      return [] as never
    })

    renderRewardsPage()
    fireEvent.click(screen.getByRole('button', { name: 'Referral progress' }))

    expect(await screen.findByText('Referrer Person')).toBeTruthy()
    expect(screen.getByText('Referred Person')).toBeTruthy()
    expect(screen.getByText('2 / 3')).toBeTruthy()
    const referralRow = screen.getByText('Referrer Person').closest('tr')
    expect(referralRow).toBeTruthy()
    expect(within(referralRow as HTMLElement).getByText('Qualified')).toBeTruthy()

    fireEvent.change(screen.getByRole('combobox', { name: 'Referral status' }), {
      target: { value: 'qualified' },
    })

    await waitFor(() => {
      expect(apiRequest).toHaveBeenCalledWith(
        '/admin/reward-claims/referrals?limit=100&status=qualified',
        {},
        'test-token',
      )
    })
  })
})

describe('RewardsPage milestone progress', () => {
  afterEach(() => {
    cleanup()
    vi.clearAllMocks()
  })

  it('shows completed-order progress and filters by campaign activity', async () => {
    setAdmin()
    vi.mocked(apiRequest).mockImplementation(async (path) => {
      if (path === '/admin/campaigns?limit=100') return [milestoneCampaign] as never
      if (path.startsWith('/admin/reward-claims/milestones?')) return [milestoneProgress] as never
      return [] as never
    })

    renderRewardsPage()
    fireEvent.click(screen.getByRole('button', { name: 'Milestone progress' }))

    expect(await screen.findByText('Milestone Customer')).toBeTruthy()
    expect(screen.getByText('3 / 5 orders')).toBeTruthy()
    expect(screen.getByText('In Progress')).toBeTruthy()
    expect(screen.getByText(/customers with at least one qualifying completed order/i)).toBeTruthy()

    fireEvent.change(screen.getByRole('combobox', { name: 'Milestone campaign activity' }), {
      target: { value: 'true' },
    })

    await waitFor(() => {
      expect(apiRequest).toHaveBeenCalledWith(
        '/admin/reward-claims/milestones?limit=100&is_active=true',
        {},
        'test-token',
      )
    })
  })
})
