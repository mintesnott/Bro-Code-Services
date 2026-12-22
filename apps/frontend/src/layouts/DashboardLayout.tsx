import { useEffect, useState } from 'react'
import logo from '../assets/logo.png'
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from '../auth/useAuth'
import type { AdminRole } from '../types/auth'

interface NavigationItem {
  label: string
  path: string
  roles: AdminRole[]
  icon: string
}

interface NavigationGroup {
  label: string
  items: NavigationItem[]
}

const allRoles: AdminRole[] = ['super_admin', 'admin', 'support']

const navigation: NavigationGroup[] = [
  {
    label: 'WORKSPACE',
    items: [
      { label: 'Overview', path: '/dashboard', roles: allRoles, icon: 'grid' },
      { label: 'Orders', path: '/orders', roles: allRoles, icon: 'package' },
      { label: 'Reports', path: '/reports', roles: allRoles, icon: 'chart' },
    ],
  },
  {
    label: 'OPERATIONS',
    items: [
      { label: 'Payments', path: '/payments', roles: ['super_admin', 'admin'], icon: 'wallet' },
      { label: 'Wallet', path: '/wallet', roles: ['super_admin', 'admin'], icon: 'wallet' },
      { label: 'Catalog', path: '/catalog', roles: ['super_admin', 'admin'], icon: 'layers' },
      { label: 'Rewards', path: '/rewards', roles: ['super_admin', 'admin'], icon: 'gift' },
      { label: 'Telegram', path: '/telegram', roles: allRoles, icon: 'send' },
    ],
  },
  {
    label: 'ADMINISTRATION',
    items: [
      { label: 'Admin management', path: '/admins', roles: ['super_admin'], icon: 'users' },
      { label: 'System settings', path: '/settings', roles: ['super_admin'], icon: 'settings' },
      { label: 'My account', path: '/account', roles: allRoles, icon: 'user' },
    ],
  },
]

const roleLabels: Record<AdminRole, string> = {
  super_admin: 'Super Admin',
  admin: 'Administrator',
  support: 'Support',
}

const pageTitles: Record<string, string> = {
  '/dashboard': 'Overview',
  '/orders': 'Orders',
  '/reports': 'Reports & Analytics',
  '/payments': 'Payment management',
  '/wallet': 'Wallet management',
  '/catalog': 'Product catalog',
  '/rewards': 'Rewards & campaigns',
  '/telegram': 'Telegram connection',
  '/admins': 'Admin management',
  '/settings': 'System settings',
  '/account': 'My account',
}

function NavIcon({ name }: { name: string }) {
  const paths: Record<string, string> = {
    grid: 'M3 3h7v7H3z M14 3h7v7h-7z M14 14h7v7h-7z M3 14h7v7H3z',
    package: 'm12 3 9 5-9 5-9-5 9-5z M3 8v9l9 5 9-5V8 M12 13v9',
    chart: 'M3 3v18h18 M8 15l4-4 4 3 5-7',
    wallet: 'M3 6.5A2.5 2.5 0 0 1 5.5 4H20v16H5.5A2.5 2.5 0 0 1 3 17.5z M3 7h17 M16 13h4',
    layers: 'm12 3 9 5-9 5-9-5 9-5z M3 12l9 5 9-5 M3 16l9 5 9-5',
    gift: 'M20 12v9H4v-9 M2 7h20v5H2z M12 7v14 M12 7H7.5a2.5 2.5 0 1 1 2.5-2.5V7z M12 7h4.5A2.5 2.5 0 1 0 14 4.5V7z',
    send: 'm22 2-7 20-4-9-9-4 20-7z M22 2 11 13',
    users: 'M16 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2 M10 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8z M20 8v6 M23 11h-6',
    settings: 'M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8z M19.4 15a1.7 1.7 0 0 0 .3 1.9l.1.1-1.7 1.7-.1-.1a1.7 1.7 0 0 0-1.9-.3 1.7 1.7 0 0 0-1 1.5v.2h-2.4v-.2a1.7 1.7 0 0 0-1-1.5 1.7 1.7 0 0 0-1.9.3l-.1.1L8 17l.1-.1a1.7 1.7 0 0 0 .3-1.9 1.7 1.7 0 0 0-1.5-1H6.7v-2.4h.2a1.7 1.7 0 0 0 1.5-1 1.7 1.7 0 0 0-.3-1.9L8 8.6l1.7-1.7.1.1a1.7 1.7 0 0 0 1.9.3 1.7 1.7 0 0 0 1-1.5v-.2h2.4v.2a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.9-.3l.1-.1 1.7 1.7-.1.1a1.7 1.7 0 0 0-.3 1.9 1.7 1.7 0 0 0 1.5 1h.2V14h-.2a1.7 1.7 0 0 0-1.5 1z',
    user: 'M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2 M12 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8z',
  }

  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
      className="size-[18px] shrink-0"
    >
      <path d={paths[name] ?? paths.grid} />
    </svg>
  )
}

export default function DashboardLayout() {
  const { admin, logout } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const [logoutConfirmationOpen, setLogoutConfirmationOpen] = useState(false)
  const [theme, setTheme] = useState<'light' | 'dark'>(() => {
    try {
      return window.localStorage.getItem('bc5g-admin-theme') === 'dark' ? 'dark' : 'light'
    } catch {
      return 'light'
    }
  })

  useEffect(() => {
    try {
      window.localStorage.setItem('bc5g-admin-theme', theme)
    } catch {
      // The dashboard still works when browser storage is unavailable.
    }
  }, [theme])

  if (!admin) return null

  function handleLogout() {
    setLogoutConfirmationOpen(true)
  }

  function confirmLogout() {
    setLogoutConfirmationOpen(false)
    logout()
    navigate('/login', { replace: true })
  }

  const pageTitle = pageTitles[location.pathname] ?? 'Workspace'
  const visibleGroups = navigation
    .map((group) => ({
      ...group,
      items: group.items.filter((item) => item.roles.includes(admin.role)),
    }))
    .filter((group) => group.items.length > 0)

  return (
    <div className="app-shell" data-theme={theme}>
      <aside className="app-sidebar">
        <div className="sidebar-brand">
          <img className="brand-logo" src={logo} alt="Bro Code logo" />
          <div className="min-w-0">
            <strong className="block text-[15px] font-bold tracking-tight text-white">
              Bro Code
            </strong>
            <span className="mt-0.5 block text-[11px] text-slate-400">
              Management workspace
            </span>
          </div>
        </div>

        <nav className="sidebar-navigation" aria-label="Main navigation">
          {visibleGroups.map((group) => (
            <div className="nav-group" key={group.label}>
              <p className="nav-group-label">{group.label}</p>
              {group.items.map((item) => (
                <NavLink
                  key={item.path}
                  to={item.path}
                  end={item.path === '/dashboard'}
                  className={({ isActive }) =>
                    `nav-item${isActive ? ' nav-item-active' : ''}`
                  }
                >
                  <NavIcon name={item.icon} />
                  <span>{item.label}</span>
                </NavLink>
              ))}
            </div>
          ))}
        </nav>

        <div className="sidebar-account">
          <div className="flex min-w-0 items-center gap-3">
            <div className="avatar-mark">
              {admin.full_name.charAt(0).toUpperCase()}
            </div>
            <div className="min-w-0 flex-1">
              <strong className="block truncate text-xs font-semibold text-white">
                {admin.full_name}
              </strong>
              <span className="mt-1 block text-[11px] text-slate-400">
                {roleLabels[admin.role] ?? admin.role}
              </span>
            </div>
          </div>
          <button className="logout-button" onClick={handleLogout}>
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" className="size-4">
              <path strokeLinecap="round" strokeLinejoin="round" d="M10 17l5-5-5-5 M15 12H3 M12 3h6a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-6" />
            </svg>
            Sign out
          </button>
        </div>
      </aside>

      <main className="app-main">
        <header className="app-topbar">
          <div className="min-w-0">
            <p className="topbar-eyebrow">BRO CODE / WORKSPACE</p>
            <h1 className="topbar-title">{pageTitle}</h1>
          </div>
          <div className="topbar-actions">
            <button
              type="button"
              className="theme-toggle-button"
              onClick={() => setTheme((current) => current === 'light' ? 'dark' : 'light')}
              aria-label={theme === 'light' ? 'Switch to dark mode' : 'Switch to light mode'}
              aria-pressed={theme === 'dark'}
              title={theme === 'light' ? 'Switch to dark mode' : 'Switch to light mode'}
            >
              {theme === 'light' ? (
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                  <circle cx="12" cy="12" r="4" />
                  <path d="M12 2v2m0 16v2M4.93 4.93l1.42 1.42m11.3 11.3 1.42 1.42M2 12h2m16 0h2M4.93 19.07l1.42-1.42m11.3-11.3 1.42-1.42" />
                </svg>
              ) : (
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                  <path d="M20.9 13A9 9 0 0 1 11 3.1 9 9 0 1 0 20.9 13Z" />
                </svg>
              )}
              <span>{theme === 'light' ? 'Light' : 'Dark'}</span>
            </button>
            <button
              type="button"
              className="mobile-logout-button"
              onClick={handleLogout}
              aria-label="Sign out"
            >
              <svg
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.8"
                className="size-4"
                aria-hidden="true"
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  d="M10 17l5-5-5-5 M15 12H3 M12 3h6a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-6"
                />
              </svg>
              <span>Sign out</span>
            </button>
            <div className="topbar-status">
              <span className="status-dot" />
              <span className="topbar-status-label">System active</span>
            </div>
          </div>
        </header>

        <section className="page-content">
          <Outlet />
        </section>

        <footer className="app-footer">
          <span>© {new Date().getFullYear()} Bro Code. All rights reserved.</span>
          <span className="footer-developer">
            Developed by <strong>Melos K.</strong>
            <span className="footer-separator">·</span>
            <a href="mailto:mintemelos@gmail.com">mintemelos@gmail.com</a>
          </span>
        </footer>
      </main>

      {logoutConfirmationOpen && (
        <div
          className="logout-dialog-backdrop"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget) {
              setLogoutConfirmationOpen(false)
            }
          }}
        >
          <section
            className="logout-dialog"
            role="alertdialog"
            aria-modal="true"
            aria-labelledby="logout-dialog-title"
            aria-describedby="logout-dialog-description"
          >
            <div className="logout-dialog-icon">
              <svg
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.8"
                aria-hidden="true"
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  d="M10 17l5-5-5-5 M15 12H3 M12 3h6a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-6"
                />
              </svg>
            </div>

            <p className="logout-dialog-eyebrow">BRO CODE</p>
            <h2 id="logout-dialog-title">Sign out of your workspace?</h2>
            <p id="logout-dialog-description">
              Are you sure you want to end your current session? You will need
              to sign in again to access your business workspace.
            </p>

            <div className="logout-dialog-actions">
              <button
                type="button"
                className="logout-cancel-button"
                onClick={() => setLogoutConfirmationOpen(false)}
                autoFocus
              >
                Cancel
              </button>
              <button
                type="button"
                className="logout-confirm-button"
                onClick={confirmLogout}
              >
                Yes, sign out
              </button>
            </div>
          </section>
        </div>
      )}
    </div>
  )
}
