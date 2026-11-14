import { useAuth } from '../auth/useAuth'

const descriptions: Record<string, string> = {
  super_admin: 'You have access to all administrative areas.',
  admin: 'You can manage your assigned orders, payments, and catalog.',
  support: 'You can access and manage customer orders.',
}

export default function DashboardPage() {
  const { admin } = useAuth()

  return (
    <div className="max-w-4xl rounded-xl border border-slate-200 bg-white p-7 shadow-sm">
      <p className="mb-2 text-[11px] font-extrabold tracking-widest text-slate-500">
        OVERVIEW
      </p>
      <h2 className="text-2xl font-bold text-brand-dark">
        Welcome, {admin?.full_name}
      </h2>
      <p className="mt-2 text-sm leading-6 text-slate-500">
        {admin ? descriptions[admin.role] : ''}
      </p>

      <div className="mt-7 grid gap-2 rounded-lg border border-blue-100 bg-blue-50 p-5 text-sm">
        <strong className="text-brand">Authentication is connected.</strong>
        <span className="leading-6 text-slate-600">
          Your account has been verified by the backend. Dashboard modules
          will be added in the next development phases.
        </span>
      </div>
    </div>
  )
}
