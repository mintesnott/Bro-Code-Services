import { Navigate, Outlet } from 'react-router-dom'
import { useAuth } from '../auth/useAuth'

export default function ProtectedRoute() {
  const { token, admin, loading } = useAuth()

  if (loading) {
    return <div className="page-loading">Loading your workspace...</div>
  }

  if (!token || !admin) {
    return <Navigate to="/login" replace />
  }

  return <Outlet />
}
