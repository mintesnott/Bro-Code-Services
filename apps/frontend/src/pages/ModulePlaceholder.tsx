import { useLocation } from 'react-router-dom'

const titles: Record<string, string> = {
  '/orders': 'Orders',
  '/payments': 'Payments',
  '/catalog': 'Catalog',
  '/admins': 'Admin management',
  '/settings': 'System settings',
}

export default function ModulePlaceholder() {
  const location = useLocation()
  const title = titles[location.pathname] ?? 'Workspace'

  return (
    <div className="max-w-4xl rounded-xl border border-slate-200 bg-white p-7 shadow-sm">
      <p className="mb-2 text-[11px] font-extrabold tracking-widest text-slate-500">
        WORKSPACE MODULE
      </p>
      <h2 className="text-2xl font-bold text-brand-dark">{title}</h2>
      <p className="mt-2 text-sm leading-6 text-slate-500">
        This module will be implemented in its planned development phase.
      </p>
    </div>
  )
}
