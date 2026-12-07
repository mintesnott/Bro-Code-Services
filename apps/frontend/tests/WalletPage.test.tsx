import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import WalletPage from '../src/pages/WalletPage'
import { useAuth } from '../src/auth/useAuth'
import { apiRequest } from '../src/api/client'

vi.mock('../src/auth/useAuth', () => ({ useAuth: vi.fn() }))
vi.mock('../src/api/client', () => ({ apiRequest: vi.fn() }))

function renderWalletPage() {
  return render(
    <MemoryRouter initialEntries={['/wallet']}>
      <Routes>
        <Route path="/wallet" element={<WalletPage />} />
      </Routes>
    </MemoryRouter>,
  )
}

describe('WalletPage access control', () => {
  afterEach(() => {
    cleanup()
    vi.clearAllMocks()
  })

  it('blocks support users from direct access without requesting wallet data', () => {
    vi.mocked(useAuth).mockReturnValue({
      admin: { full_name: 'Test Support', role: 'support' },
      logout: vi.fn(),
      token: 'support-token',
      loading: false,
      login: vi.fn(),
    } as unknown as ReturnType<typeof useAuth>)

    renderWalletPage()

    expect(screen.getByRole('alert').textContent).toContain('do not have permission')
    expect(apiRequest).not.toHaveBeenCalled()
  })
})


const pendingDeposit = {
  id: 'deposit-1',
  customer_id: 'customer-1',
  customer_full_name: 'Test Customer',
  customer_telegram_id: 123456,
  amount: '500.00',
  currency: 'ETB',
  method: 'telebirr',
  status: 'pending',
  receiving_account_id: 'account-1',
  claimed_reference: 'CLAIM-500',
  payer_name: 'Test Payer',
  payer_phone: '0911000000',
  proof_url: null,
  verification_method: null,
  review_reason: null,
  admin_note: null,
  reviewed_by: null,
  reviewed_at: null,
  created_at: '2026-12-03T10:00:00Z',
  verified_at: null,
}

const mismatchedTransaction = {
  id: 'transaction-1',
  method: 'cbe_birr',
  reference: 'BANK-REF-450',
  amount: '450.00',
  currency: 'ETB',
  received_at: '2026-12-03T10:05:00Z',
  payment_id: null,
  receiving_account_id: 'account-1',
}

function mockWalletApi() {
  vi.mocked(apiRequest).mockImplementation(async (path) => {
    if (path.startsWith('/admin/wallet-deposits')) {
      return [pendingDeposit] as never
    }
    if (path === '/admin/wallet-summary') {
      return {
        total_customer_liability: '0.00',
        customers_with_positive_balance: 0,
        total_verified_incoming_funds: '0.00',
        total_wallet_customers: 0,
        receiving_accounts: [],
      } as never
    }
    if (path.startsWith('/admin/wallet-customers')) {
      return { items: [], total: 0, limit: 50, offset: 0 } as never
    }
    if (path.includes('status=unmatched')) {
      return [mismatchedTransaction] as never
    }
    return [] as never
  })
}

function setWalletAdmin(role: 'admin' | 'super_admin') {
  vi.mocked(useAuth).mockReturnValue({
    admin: { full_name: 'Test Admin', role },
    logout: vi.fn(),
    token: 'test-token',
    loading: false,
    login: vi.fn(),
  } as unknown as ReturnType<typeof useAuth>)
}

describe('WalletPage bank evidence review', () => {
  afterEach(() => {
    cleanup()
    vi.clearAllMocks()
  })

  it('shows mismatched evidence and requires a super-admin override note', async () => {
    setWalletAdmin('super_admin')
    mockWalletApi()

    renderWalletPage()

    fireEvent.click(screen.getByRole('button', { name: 'Deposit Requests' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Approve deposit' }))

    const select = await screen.findByLabelText('Bank transaction evidence')
    expect(screen.getByRole('option', { name: /BANK-REF-450.*450 ETB.*Cbe Birr.*amount differs, method differs/ })).toBeTruthy()

    fireEvent.change(select, { target: { value: 'transaction-1' } })

    expect(screen.getByRole('alert').textContent).toContain('amount, payment method')
    expect((within(screen.getByRole('dialog')).getByRole('button', { name: 'Confirm approval' }) as HTMLButtonElement).disabled).toBe(true)

    fireEvent.change(screen.getByLabelText(/Admin note/), {
      target: { value: 'Verified transfer' },
    })

    await waitFor(() => {
      expect((within(screen.getByRole('dialog')).getByRole('button', { name: 'Confirm approval' }) as HTMLButtonElement).disabled).toBe(false)
    })
  })

  it('prevents a regular admin from approving mismatched evidence', async () => {
    setWalletAdmin('admin')
    mockWalletApi()

    renderWalletPage()

    fireEvent.click(screen.getByRole('button', { name: 'Deposit Requests' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Approve deposit' }))

    const select = await screen.findByLabelText('Bank transaction evidence')
    fireEvent.change(select, { target: { value: 'transaction-1' } })

    expect(screen.getByRole('alert').textContent).toContain(
      'A super-admin must review this transaction before the deposit can be approved.',
    )
    expect((within(screen.getByRole('dialog')).getByRole('button', { name: 'Confirm approval' }) as HTMLButtonElement).disabled).toBe(true)
  })
})
