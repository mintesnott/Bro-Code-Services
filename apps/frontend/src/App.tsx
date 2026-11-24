import { lazy, Suspense } from 'react'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { AuthProvider } from './auth/AuthProvider'
import ProtectedRoute from './components/ProtectedRoute'
import DashboardLayout from './layouts/DashboardLayout'

const DashboardPage = lazy(() => import('./pages/DashboardPage'))
const LoginPage = lazy(() => import('./pages/LoginPage'))
const ReportsPage = lazy(() => import('./pages/ReportsPage'))
const OrdersPage = lazy(() => import('./pages/OrdersPage'))
const PaymentsPage = lazy(() => import('./pages/PaymentsPage'))
const CatalogPage = lazy(() => import('./pages/CatalogPage'))
const AdminsPage = lazy(() => import('./pages/AdminsPage'))
const MyAccountPage = lazy(() => import('./pages/MyAccountPage'))
const SystemSettingsPage = lazy(() => import('./pages/SystemSettingsPage'))
const TelegramConnectorPage = lazy(() => import('./pages/TelegramConnectorPage'))
const RewardsPage = lazy(() => import('./pages/RewardsPage'))

function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <Suspense
          fallback={
            <div className="grid min-h-screen place-items-center bg-slate-50 text-sm text-slate-500">
              Loading page...
            </div>
          }
        >
          <Routes>
            <Route path="/login" element={<LoginPage />} />

            <Route element={<ProtectedRoute />}>
              <Route element={<DashboardLayout />}>
                <Route path="/dashboard" element={<DashboardPage />} />
                <Route path="/reports" element={<ReportsPage />} />
                <Route path="/orders" element={<OrdersPage />} />
                <Route path="/payments" element={<PaymentsPage />} />
                <Route path="/catalog" element={<CatalogPage />} />
                <Route path="/admins" element={<AdminsPage />} />
                <Route path="/account" element={<MyAccountPage />} />
                <Route path="/settings" element={<SystemSettingsPage />} />
                <Route path="/telegram" element={<TelegramConnectorPage />} />
                <Route path="/rewards" element={<RewardsPage />} />
              </Route>
            </Route>

            <Route path="/" element={<Navigate to="/dashboard" replace />} />
            <Route path="*" element={<Navigate to="/dashboard" replace />} />
          </Routes>
        </Suspense>
      </AuthProvider>
    </BrowserRouter>
  )
}

export default App
