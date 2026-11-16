import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { AuthProvider } from './auth/AuthProvider'
import ProtectedRoute from './components/ProtectedRoute'
import DashboardLayout from './layouts/DashboardLayout'
import DashboardPage from './pages/DashboardPage'
import LoginPage from './pages/LoginPage'
import ReportsPage from './pages/ReportsPage'
import OrdersPage from './pages/OrdersPage'
import PaymentsPage from './pages/PaymentsPage'
import CatalogPage from './pages/CatalogPage'
import AdminsPage from './pages/AdminsPage'
import MyAccountPage from './pages/MyAccountPage'
import SystemSettingsPage from './pages/SystemSettingsPage'
import TelegramConnectorPage from './pages/TelegramConnectorPage'
import RewardsPage from './pages/RewardsPage'

function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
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
      </AuthProvider>
    </BrowserRouter>
  )
}

export default App
