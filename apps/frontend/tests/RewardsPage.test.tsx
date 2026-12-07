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
