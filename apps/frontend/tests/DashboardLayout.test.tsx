import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import DashboardLayout from '../src/layouts/DashboardLayout'
import { useAuth } from '../src/auth/useAuth'

vi.mock('../src/auth/useAuth', () => ({
  useAuth: vi.fn(),
}))

function renderDashboard() {
  return render(
    <MemoryRouter initialEntries={['/dashboard']}>
      <Routes>
        <Route element={<DashboardLayout />}>
          <Route path="/dashboard" element={<div>Dashboard test page</div>} />
        </Route>
      </Routes>
    </MemoryRouter>,
  )
}

describe('DashboardLayout theme preference', () => {
  beforeEach(() => {
    localStorage.clear()
    vi.mocked(useAuth).mockReturnValue({
      admin: { full_name: 'Test Admin', role: 'super_admin' },
      logout: vi.fn(),
      token: null,
      loading: false,
      login: vi.fn(),
    } as unknown as ReturnType<typeof useAuth>)
  })

  afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
  })

  it('shows Wallet navigation to administrators', () => {
    renderDashboard()

    expect(screen.getByRole('link', { name: 'Wallet' })).not.toBeNull()
  })

  it('hides Wallet navigation from support users', () => {
    vi.mocked(useAuth).mockReturnValue({
      admin: { full_name: 'Test Support', role: 'support' },
      logout: vi.fn(),
      token: null,
      loading: false,
      login: vi.fn(),
    } as unknown as ReturnType<typeof useAuth>)

    renderDashboard()

    expect(screen.queryByRole('link', { name: 'Wallet' })).toBeNull()
  })

  it('starts in light mode when no preference is saved', () => {
    const { container } = renderDashboard()

    expect(container.querySelector('.app-shell')?.getAttribute('data-theme')).toBe('light')
    expect(screen.getByRole('button', { name: 'Switch to dark mode' })).not.toBeNull()
  })

  it('restores dark mode from local storage', () => {
    localStorage.setItem('bc5g-admin-theme', 'dark')
    const { container } = renderDashboard()

    expect(container.querySelector('.app-shell')?.getAttribute('data-theme')).toBe('dark')
    expect(screen.getByRole('button', { name: 'Switch to light mode' })).not.toBeNull()
  })

  it('switches to dark mode and persists the preference', () => {
    const { container } = renderDashboard()

    fireEvent.click(screen.getByRole('button', { name: 'Switch to dark mode' }))

    expect(container.querySelector('.app-shell')?.getAttribute('data-theme')).toBe('dark')
    expect(localStorage.getItem('bc5g-admin-theme')).toBe('dark')
  })

  it('switches back to light mode and persists the preference', () => {
    localStorage.setItem('bc5g-admin-theme', 'dark')
    const { container } = renderDashboard()

    fireEvent.click(screen.getByRole('button', { name: 'Switch to light mode' }))

    expect(container.querySelector('.app-shell')?.getAttribute('data-theme')).toBe('light')
    expect(localStorage.getItem('bc5g-admin-theme')).toBe('light')
  })

  it('continues rendering when browser storage is unavailable', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('Storage unavailable')
    })
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('Storage unavailable')
    })

    const { container } = renderDashboard()

    expect(container.querySelector('.app-shell')?.getAttribute('data-theme')).toBe('light')
    expect(screen.queryByText('Dashboard test page')).not.toBeNull()
  })
})
