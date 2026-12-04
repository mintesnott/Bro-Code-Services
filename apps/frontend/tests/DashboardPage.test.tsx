import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import DashboardPage from '../src/pages/DashboardPage'
import { useAuth } from '../src/auth/useAuth'
import { apiRequest } from '../src/api/client'

vi.mock('../src/auth/useAuth', () => ({ useAuth: vi.fn() }))
vi.mock('../src/api/client', () => ({ apiRequest: vi.fn() }))

const dashboardData = {
  timezone: 'Africa/Addis_Ababa',
  generated_at: '2026-12-04T09:00:00Z',
  customers: { total: 20, new_today: 2 },
  orders: {
    total: 10,
    today: 1,
    status_counts: { completed: 8, pending_payment: 2 },
    recent: [],
  },
  payments: {
    verified_payment_count: 5,
    pending_payment_reviews: 1,
    matched_bank_receipts: [],
    manual_overrides: [],
    wallet: {
      total_wallet_customers: 3,
      customers_with_positive_balance: 2,
      liability_by_currency: [
        { currency: 'ETB', total_balance: '120.50', account_count: 2 },
        { currency: 'USD', total_balance: '5.00', account_count: 1 },
      ],
      verified_deposits_today: [
        {
          currency: 'ETB',
          method: 'telebirr',
          count: 2,
          total_amount: '50.00',
        },
        {
          currency: 'USD',
          method: 'bank_transfer',
          count: 1,
          total_amount: '25.00',
        },
      ],
    },
  },
}

function setAdmin(role: 'super_admin' | 'support' = 'super_admin') {
  vi.mocked(useAuth).mockReturnValue({
    admin: { full_name: 'Test Admin', role },
    logout: vi.fn(),
    token: 'test-token',
    loading: false,
    login: vi.fn(),
  } as unknown as ReturnType<typeof useAuth>)
}

function mockDashboard(data: typeof dashboardData | null) {
  vi.mocked(apiRequest).mockResolvedValue(data as never)
}

describe('DashboardPage wallet overview', () => {
  afterEach(() => {
    cleanup()
    vi.clearAllMocks()
  })

  it('shows wallet customers, currency-separated liabilities, and verified deposits', async () => {
    setAdmin()
    mockDashboard(dashboardData)

    render(<DashboardPage />)

    expect(await screen.findByText('Wallet overview')).toBeTruthy()
    expect(screen.getByText('3')).toBeTruthy()
    expect(screen.getByText('2 with a positive balance')).toBeTruthy()
    expect(screen.getByText('120.5 ETB')).toBeTruthy()
    expect(screen.getByText('5 USD')).toBeTruthy()
    expect(screen.getByText('Telebirr')).toBeTruthy()
    expect(screen.getByText('50 ETB')).toBeTruthy()
    expect(screen.getByText('Bank Transfer')).toBeTruthy()
    expect(screen.getByText('25 USD')).toBeTruthy()
    expect(screen.getByText(/Current wallet balances and verified deposits today/)).toBeTruthy()
  })

  it('shows empty states when there are no wallet balances or verified deposits', async () => {
    setAdmin()
    mockDashboard({
      ...dashboardData,
      payments: {
        ...dashboardData.payments,
        wallet: {
          total_wallet_customers: 0,
          customers_with_positive_balance: 0,
          liability_by_currency: [],
          verified_deposits_today: [],
        },
      },
    })

    render(<DashboardPage />)

    expect(await screen.findByText('Wallet overview')).toBeTruthy()
    expect(screen.getByText('No wallet balances.')).toBeTruthy()
    expect(screen.getByText('No verified wallet deposits today.')).toBeTruthy()
  })

  it('hides wallet and payment details from support users', async () => {
    setAdmin('support')
    mockDashboard({ ...dashboardData, payments: null } as never)

    render(<DashboardPage />)

    expect(await screen.findByText('Payment overview')).toBeTruthy()
    expect(screen.queryByText('Wallet overview')).toBeNull()
    expect(screen.getByText('Financial information is not available for your account.')).toBeTruthy()
  })
})
