import { NavLink, Outlet, useNavigate } from 'react-router-dom'
import { useAuth } from '../auth/useAuth'
import type { AdminRole } from '../types/auth'

interface NavigationItem {
  label: string
  path: string
  roles: AdminRole[]
}

const allRoles: AdminRole[] = ['super_admin', 'admin', 'support']

const navigation: NavigationItem[] = [
  { label: 'Overview', path: '/dashboard', roles: allRoles },
  { label: 'My Account', path: '/account', roles: allRoles },
  { label: 'Telegram', path: '/telegram', roles: allRoles },
  { label: 'Reports', path: '/reports', roles: allRoles },
  { label: 'Orders', path: '/orders', roles: allRoles },
  { label: 'Payments', path: '/payments', roles: ['super_admin', 'admin'] },
  { label: 'Catalog', path: '/catalog', roles: ['super_admin', 'admin'] },
  { label: 'Rewards', path: '/rewards', roles: ['super_admin', 'admin'] },
  { label: 'Admin management', path: '/admins', roles: ['super_admin'] },
  { label: 'System settings', path: '/settings', roles: ['super_admin'] },
]

const roleLabels: Record<AdminRole, string> = {
  super_admin: 'Super Admin',
  admin: 'Admin',
  support: 'Support',
}

export default function DashboardLayout() {
  const { admin, logout } = useAuth()
  const navigate = useNavigate()

  if (!admin) return null

  function handleLogout() {
    logout()
    navigate('/login', { replace: true })
  }

  return (
    <div className="min-h-screen bg-surface md:flex">
      <aside className="flex min-h-0 w-full flex-col bg-brand-dark p-4 text-white md:min-h-screen md:w-64 md:p-5">
        <div className="flex items-center gap-3 border-b border-white/10 px-2 pb-5">
          <div className="grid size-10 place-items-center rounded-xl border border-white/15 bg-blue-900 text-sm font-extrabold">
            BC
          </div>
          <div>
            <strong className="block text-sm">Bro Code 5G</strong>
            <span className="mt-1 block text-xs text-slate-400">Administration</span>
          </div>
        </div>

        <p className="px-2 pb-2 pt-6 text-[10px] font-extrabold tracking-widest text-slate-400">
          WORKSPACE
        </p>

        <nav className="flex gap-1 overflow-x-auto md:grid md:overflow-visible">
          {navigation
            .filter((item) => item.roles.includes(admin.role))
            .map((item) => (
              <NavLink
                key={item.path}
                to={item.path}
                end={item.path === '/dashboard'}
                className={({ isActive }) =>
                  `shrink-0 rounded-lg px-3 py-3 text-sm transition ${
                    isActive
                      ? 'bg-blue-900 text-white'
                      : 'text-slate-300 hover:bg-white/10 hover:text-white'
                  }`
                }
              >
                {item.label}
              </NavLink>
            ))}
        </nav>

        <div className="mt-4 flex items-center gap-3 border-t border-white/10 pt-4 md:mt-auto">
          <div className="grid size-9 shrink-0 place-items-center rounded-full bg-blue-100 font-bold text-brand">
            {admin.full_name.charAt(0).toUpperCase()}
          </div>
          <div className="min-w-0 flex-1">
            <strong className="block truncate text-xs">{admin.full_name}</strong>
            <span className="mt-1 block text-[11px] text-slate-400">
              {roleLabels[admin.role] ?? admin.role}
            </span>
          </div>
          <button
            className="text-xs text-slate-300 hover:text-white"
            onClick={handleLogout}
          >
            Log out
          </button>
        </div>
      </aside>

      <main className="min-w-0 flex-1">
        <header className="flex min-h-24 items-center justify-between border-b border-slate-200 bg-white px-5 py-5 sm:px-9">
          <div>
            <span className="text-[10px] font-bold tracking-widest text-slate-400">
              BRO CODE 5G / WORKSPACE
            </span>
            <h1 className="mt-1.5 text-xl font-bold text-brand-dark">
              Administration
            </h1>
          </div>
          <span className="rounded-full bg-green-50 px-3 py-2 text-[11px] font-semibold text-green-700">
            ● Account active
          </span>
        </header>

        <section className="p-5 sm:p-9">
          <Outlet />
        </section>
      </main>
    </div>
  )
}
