import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import OrdersPage from '../src/pages/OrdersPage'
import { useAuth } from '../src/auth/useAuth'
import { apiRequest } from '../src/api/client'

vi.mock('../src/auth/useAuth', () => ({ useAuth: vi.fn() }))
vi.mock('../src/api/client', () => ({ apiRequest: vi.fn() }))

const customer = {
  id: 'customer-1',
  telegram_id: 123456,
  full_name: 'Test Customer',
  telegram_username: 'testcustomer',
  phone: '0911000000',
  is_blocked: false,
}

const order = {
  id: 'order-1',
  order_number: 'BC-2026-0001',
  customer_id: 'customer-1',
  status: 'pending_payment',
  subtotal_amount: '100.00',
  discount_amount: '25.00',
  total_amount: '75.00',
  currency: 'ETB',
  notes: null,
  expires_at: '2026-12-04T10:00:00Z',
  created_at: '2026-12-03T10:00:00Z',
  items: [
    {
      id: 'item-1',
      product_id: 'product-1',
      product_name: 'Test Product',
      unit_price: '100.00',
      quantity: 1,
      fulfillment_status: 'pending',
      customer_input: null,
      is_gift: false,
      recipient_snapshot: null,
    },
  ],
  customer,
  latest_payment: null,
  assigned_admin: null,
}

const appliedReward = {
  campaign_id: 'campaign-1',
  campaign_name: 'December Discount',
  campaign_type: 'discount',
  reward_type: 'percentage',
  reward_value: '25.00',
  currency: 'ETB',
  claim_status: 'redeemed',
  reserved_cost: '25.00',
  actual_cost: '25.00',
}

function detail(status: string) {
  return {
    ...order,
    status,
    payments: [],
    applied_reward: appliedReward,
  }
}

function setAdmin() {
  vi.mocked(useAuth).mockReturnValue({
    admin: { full_name: 'Test Admin', role: 'super_admin' },
    logout: vi.fn(),
    token: 'test-token',
    loading: false,
    login: vi.fn(),
  } as unknown as ReturnType<typeof useAuth>)
}

function mockOrdersApi(status = 'pending_payment') {
  const orderDetail = detail(status)

  vi.mocked(apiRequest).mockImplementation(async (path, options) => {
    if (path.startsWith('/admin/orders?')) {
      return {
        items: [{ ...order, status }],
        total: 1,
        limit: 20,
        offset: 0,
      } as never
    }

    if (path === `/admin/orders/${order.order_number}`) {
      return orderDetail as never
    }

    if (path === `/admin/orders/${order.order_number}/items/item-1/fulfillment`) {
      const nextStatus = JSON.parse(options?.body as string).status
      return {
        ...orderDetail.items[0],
        fulfillment_status: nextStatus,
      } as never
    }

    if (path === `/admin/orders/${order.order_number}/status`) {
      return { ...orderDetail, status: JSON.parse(options?.body as string).status } as never
    }

    throw new Error(`Unexpected API request: ${path}`)
  })
}

function renderOrdersPage() {
  return render(
    <MemoryRouter initialEntries={['/orders']}>
      <Routes>
        <Route path="/orders" element={<OrdersPage />} />
      </Routes>
    </MemoryRouter>,
  )
}

async function openOrderDetails() {
  fireEvent.click(await screen.findByRole('button', { name: 'View details' }))
  await screen.findByText('Order pricing')
}

describe('OrdersPage', () => {
  afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
    vi.clearAllMocks()
  })

  it('updates item fulfillment without changing the order status', async () => {
    setAdmin()
    mockOrdersApi('processing')

    renderOrdersPage()
    await openOrderDetails()

    expect(screen.getByText('Item fulfillment: Pending')).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: 'Start processing' }))

    await waitFor(() => {
      expect(apiRequest).toHaveBeenCalledWith(
        `/admin/orders/${order.order_number}/items/item-1/fulfillment`,
        expect.objectContaining({
          method: 'POST',
          body: JSON.stringify({ status: 'processing' }),
        }),
        'test-token',
      )
    })

    fireEvent.click(await screen.findByRole('button', { name: 'Mark delivered' }))

    expect(await screen.findByText('Item fulfillment: Delivered')).toBeTruthy()
    expect(apiRequest).not.toHaveBeenCalledWith(
      `/admin/orders/${order.order_number}/status`,
      expect.anything(),
      'test-token',
    )
  })

  it('shows order pricing and applied discount details', async () => {
    setAdmin()
    mockOrdersApi()

    renderOrdersPage()
    await openOrderDetails()

    expect(screen.getByText('Subtotal')).toBeTruthy()
    expect(screen.getAllByText('Discount').length).toBeGreaterThan(0)
    expect(screen.getByText('Final total')).toBeTruthy()
    expect(screen.getByText('Applied reward')).toBeTruthy()
    expect(screen.getByText('December Discount')).toBeTruthy()
    expect(screen.getByText(/Percentage · 25\.00%/)).toBeTruthy()
    expect(screen.getByText('Redeemed')).toBeTruthy()
  })

  it('does not offer a manual expired transition for pending-payment orders', async () => {
    setAdmin()
    mockOrdersApi('pending_payment')

    renderOrdersPage()
    await openOrderDetails()

    expect(screen.getByRole('button', { name: 'Move to Cancelled' })).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Move to Expired' })).toBeNull()
  })

  it('opens the wallet refund dialog and cancels without submitting', async () => {
    setAdmin()
    mockOrdersApi('paid')

    renderOrdersPage()
    await openOrderDetails()

    fireEvent.click(screen.getByRole('button', { name: 'Move to Refunded' }))

    const dialog = screen.getByRole('dialog', { name: 'Confirm wallet refund' })
    expect(dialog).toBeTruthy()
    expect(within(dialog).getByText(order.order_number)).toBeTruthy()
    expect(within(dialog).getByText('Test Customer')).toBeTruthy()
    expect(within(dialog).getByText('Refund amount')).toBeTruthy()
    expect(within(dialog).getByText('Refund goes to the customer\'s wallet')).toBeTruthy()
    expect(within(dialog).getByText(/does not return money to the original payment method/i)).toBeTruthy()

    expect(apiRequest).not.toHaveBeenCalledWith(
      `/admin/orders/${order.order_number}/status`,
      expect.anything(),
      'test-token',
    )

    fireEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }))

    expect(screen.queryByRole('dialog')).toBeNull()
    expect(apiRequest).not.toHaveBeenCalledWith(
      `/admin/orders/${order.order_number}/status`,
      expect.anything(),
      'test-token',
    )
  })

  it('submits the wallet refund only after explicit confirmation', async () => {
    setAdmin()
    mockOrdersApi('paid')

    renderOrdersPage()
    await openOrderDetails()

    fireEvent.click(screen.getByRole('button', { name: 'Move to Refunded' }))

    const dialog = screen.getByRole('dialog', { name: 'Confirm wallet refund' })
    expect(apiRequest).not.toHaveBeenCalledWith(
      `/admin/orders/${order.order_number}/status`,
      expect.anything(),
      'test-token',
    )

    fireEvent.click(within(dialog).getByRole('button', { name: 'Confirm refund' }))

    await waitFor(() => {
      expect(apiRequest).toHaveBeenCalledWith(
        `/admin/orders/${order.order_number}/status`,
        expect.objectContaining({
          method: 'POST',
          body: JSON.stringify({ status: 'refunded' }),
        }),
        'test-token',
      )
    })

    await waitFor(() => {
      expect(screen.queryByRole('dialog')).toBeNull()
    })
  })

  it('closes the wallet refund dialog with Escape without submitting', async () => {
    setAdmin()
    mockOrdersApi('paid')

    renderOrdersPage()
    await openOrderDetails()

    fireEvent.click(screen.getByRole('button', { name: 'Move to Refunded' }))
    expect(screen.getByRole('dialog', { name: 'Confirm wallet refund' })).toBeTruthy()

    fireEvent.keyDown(window, { key: 'Escape' })

    expect(screen.queryByRole('dialog')).toBeNull()
    expect(apiRequest).not.toHaveBeenCalledWith(
      `/admin/orders/${order.order_number}/status`,
      expect.anything(),
      'test-token',
    )
  })

})
