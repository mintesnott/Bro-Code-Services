import { useEffect, useState, type FormEvent, type ReactNode } from 'react'
import { Navigate } from 'react-router-dom'
import { apiRequest } from '../api/client'
import { useAuth } from '../auth/useAuth'

type PaymentMethod = 'telebirr' | 'cbe_birr' | 'bank_transfer'
type Tab = 'accounts' | 'devices'
type Modal = 'create-account' | 'edit-account' | 'create-device' | 'edit-device' | null

interface ReceivingAccount {
  id: string
  method: PaymentMethod
  label: string
  account_name: string
  account_number: string
  instructions: string | null
  is_active: boolean
}

interface Device {
  id: string
  name: string
  receiving_account_id: string | null
  is_active: boolean
  last_seen_at: string | null
}

interface DeviceCreated extends Device {
  api_key: string
}

type PendingConfirmation =
  | {
      kind: 'account'
      item: ReceivingAccount
      action: 'activate' | 'deactivate'
    }
  | {
      kind: 'device'
      item: Device
      action: 'activate' | 'deactivate'
    }
  | {
      kind: 'rotate-key'
      item: Device
    }

const paymentMethods: PaymentMethod[] = [
  'telebirr',
  'cbe_birr',
  'bank_transfer',
]

const inputClass =
  'mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2.5 text-sm outline-none focus:border-blue-500 focus:ring-2 focus:ring-blue-100'

const labelClass = 'block text-xs font-semibold text-slate-600'

function titleCase(value: string) {
  return value.replaceAll('_', ' ').replace(/\b\w/g, (letter) => letter.toUpperCase())
}

function dateTime(value: string | null) {
  if (!value) return 'Never connected'

  return new Intl.DateTimeFormat('en', {
    dateStyle: 'medium',
    timeStyle: 'short',
    timeZone: 'Africa/Addis_Ababa',
  }).format(new Date(value))
}

function ActiveBadge({ active }: { active: boolean }) {
  return (
    <span className={`inline-flex rounded-full px-2.5 py-1 text-[11px] font-semibold ${
      active ? 'bg-emerald-50 text-emerald-700' : 'bg-slate-100 text-slate-500'
    }`}>
      {active ? 'Active' : 'Inactive'}
    </span>
  )
}

function ModalWindow({
  title,
  children,
  onClose,
}: {
  title: string
  children: ReactNode
  onClose: () => void
}) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center overflow-y-auto bg-slate-950/50 p-4">
      <div className="my-auto max-h-[90vh] w-full max-w-xl overflow-y-auto rounded-2xl bg-white shadow-xl">
        <div className="sticky top-0 flex items-center justify-between border-b border-slate-200 bg-white px-5 py-4">
          <h2 className="text-lg font-bold text-brand-dark">{title}</h2>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close"
            className="rounded-lg px-3 py-1 text-lg text-slate-500 hover:bg-slate-100"
          >
            ×
          </button>
        </div>
        <div className="p-5">{children}</div>
      </div>
    </div>
  )
}

function EmptyState({ message }: { message: string }) {
  return (
    <div className="rounded-xl border border-dashed border-slate-300 bg-slate-50 px-6 py-12 text-center text-sm text-slate-500">
      {message}
    </div>
  )
}

export default function SystemSettingsPage() {
  const { admin, token } = useAuth()

  const [activeTab, setActiveTab] = useState<Tab>('accounts')
  const [accounts, setAccounts] = useState<ReceivingAccount[]>([])
  const [devices, setDevices] = useState<Device[]>([])
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [pageError, setPageError] = useState('')
  const [modalError, setModalError] = useState('')
  const [reloadKey, setReloadKey] = useState(0)

  const [modal, setModal] = useState<Modal>(null)
  const [selectedAccount, setSelectedAccount] = useState<ReceivingAccount | null>(null)
  const [selectedDevice, setSelectedDevice] = useState<Device | null>(null)

  const [accountForm, setAccountForm] = useState({
    method: 'telebirr' as PaymentMethod,
    label: '',
    account_name: '',
    account_number: '',
    instructions: '',
    is_active: true,
  })

  const [deviceForm, setDeviceForm] = useState({
    name: '',
    receiving_account_id: '',
    is_active: true,
  })

  const [newDeviceKey, setNewDeviceKey] = useState('')
  const [keyCopied, setKeyCopied] = useState(false)
  const [pendingConfirmation, setPendingConfirmation] =
    useState<PendingConfirmation | null>(null)
  const [confirmationError, setConfirmationError] = useState('')
  const [confirmationSaving, setConfirmationSaving] = useState(false)

  useEffect(() => {
    let active = true

    async function loadSettings() {
      if (!token) return

      setLoading(true)
      setPageError('')

      try {
        const [accountResult, deviceResult] = await Promise.all([
          apiRequest<ReceivingAccount[]>('/admin/receiving-accounts', {}, token),
          apiRequest<Device[]>('/admin/devices', {}, token),
        ])

        if (active) {
          setAccounts(accountResult)
          setDevices(deviceResult)
        }
      } catch (error) {
        if (active) {
          setPageError(
            error instanceof Error ? error.message : 'Unable to load system settings.',
          )
        }
      } finally {
        if (active) setLoading(false)
      }
    }

    void loadSettings()

    return () => {
      active = false
    }
  }, [token, reloadKey])

  if (admin && admin.role !== 'super_admin') {
    return <Navigate to="/dashboard" replace />
  }

  function closeModal() {
    setModal(null)
    setSelectedAccount(null)
    setSelectedDevice(null)
    setModalError('')
  }

  function openCreateAccount() {
    setAccountForm({
      method: 'telebirr',
      label: '',
      account_name: '',
      account_number: '',
      instructions: '',
      is_active: true,
    })
    setModalError('')
    setModal('create-account')
  }

  function openEditAccount(account: ReceivingAccount) {
    setSelectedAccount(account)
    setAccountForm({
      method: account.method,
      label: account.label,
      account_name: account.account_name,
      account_number: account.account_number,
      instructions: account.instructions ?? '',
      is_active: account.is_active,
    })
    setModalError('')
    setModal('edit-account')
  }

  function openCreateDevice() {
    setDeviceForm({
      name: '',
      receiving_account_id: '',
      is_active: true,
    })
    setModalError('')
    setModal('create-device')
  }

  function openEditDevice(device: Device) {
    setSelectedDevice(device)
    setDeviceForm({
      name: device.name,
      receiving_account_id: device.receiving_account_id ?? '',
      is_active: device.is_active,
    })
    setModalError('')
    setModal('edit-device')
  }

  async function submitAccount(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!token) return

    setSaving(true)
    setModalError('')

    const payload = {
      label: accountForm.label.trim(),
      account_name: accountForm.account_name.trim(),
      account_number: accountForm.account_number.trim(),
      instructions: accountForm.instructions.trim() || null,
      is_active: accountForm.is_active,
    }

    try {
      if (modal === 'create-account') {
        await apiRequest<ReceivingAccount>(
          '/admin/receiving-accounts',
          {
            method: 'POST',
            body: JSON.stringify({
              ...payload,
              method: accountForm.method,
            }),
          },
          token,
        )
      } else if (modal === 'edit-account' && selectedAccount) {
        await apiRequest<ReceivingAccount>(
          `/admin/receiving-accounts/${selectedAccount.id}`,
          {
            method: 'PATCH',
            body: JSON.stringify(payload),
          },
          token,
        )
      }

      closeModal()
      setReloadKey((value) => value + 1)
    } catch (error) {
      setModalError(
        error instanceof Error ? error.message : 'Unable to save receiving account.',
      )
    } finally {
      setSaving(false)
    }
  }

  async function submitDevice(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!token) return

    setSaving(true)
    setModalError('')

    const payload = {
      name: deviceForm.name.trim(),
      receiving_account_id: deviceForm.receiving_account_id || null,
    }

    try {
      if (modal === 'create-device') {
        const result = await apiRequest<DeviceCreated>(
          '/admin/devices',
          {
            method: 'POST',
            body: JSON.stringify(payload),
          },
          token,
        )

        setNewDeviceKey(result.api_key)
        setKeyCopied(false)
      } else if (modal === 'edit-device' && selectedDevice) {
        await apiRequest<Device>(
          `/admin/devices/${selectedDevice.id}`,
          {
            method: 'PATCH',
            body: JSON.stringify({
              ...payload,
              is_active: deviceForm.is_active,
            }),
          },
          token,
        )
      }

      closeModal()
      setReloadKey((value) => value + 1)
    } catch (error) {
      setModalError(
        error instanceof Error ? error.message : 'Unable to save device.',
      )
    } finally {
      setSaving(false)
    }
  }

  function requestAccountToggle(account: ReceivingAccount) {
    setConfirmationError('')
    setPendingConfirmation({
      kind: 'account',
      item: account,
      action: account.is_active ? 'deactivate' : 'activate',
    })
  }

  function requestDeviceToggle(device: Device) {
    setConfirmationError('')
    setPendingConfirmation({
      kind: 'device',
      item: device,
      action: device.is_active ? 'deactivate' : 'activate',
    })
  }

  function requestDeviceKeyRotation(device: Device) {
    setConfirmationError('')
    setPendingConfirmation({ kind: 'rotate-key', item: device })
  }

  async function confirmPendingAction() {
    if (!token || !pendingConfirmation || confirmationSaving) return

    setConfirmationSaving(true)
    setConfirmationError('')

    try {
      if (pendingConfirmation.kind === 'account') {
        const { item, action } = pendingConfirmation
        await apiRequest<ReceivingAccount>(
          `/admin/receiving-accounts/${item.id}`,
          {
            method: 'PATCH',
            body: JSON.stringify({ is_active: action === 'activate' }),
          },
          token,
        )
      } else if (pendingConfirmation.kind === 'device') {
        const { item, action } = pendingConfirmation
        await apiRequest<Device>(
          `/admin/devices/${item.id}`,
          {
            method: 'PATCH',
            body: JSON.stringify({ is_active: action === 'activate' }),
          },
          token,
        )
      } else {
        const result = await apiRequest<DeviceCreated>(
          `/admin/devices/${pendingConfirmation.item.id}/rotate-key`,
          { method: 'POST' },
          token,
        )
        setNewDeviceKey(result.api_key)
        setKeyCopied(false)
      }

      setPendingConfirmation(null)
      setReloadKey((value) => value + 1)
    } catch (error) {
      setConfirmationError(
        error instanceof Error ? error.message : 'Unable to complete this action.',
      )
    } finally {
      setConfirmationSaving(false)
    }
  }

  async function copyDeviceKey() {
    try {
      await navigator.clipboard.writeText(newDeviceKey)
      setKeyCopied(true)
    } catch {
      setPageError('Clipboard access failed. Select and copy the key manually.')
    }
  }

  function closeKeyModal() {
    setNewDeviceKey('')
    setKeyCopied(false)
  }

  const activeAccounts = accounts.filter((account) => account.is_active).length
  const activeDevices = devices.filter((device) => device.is_active).length

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-bold text-brand-dark">System settings</h1>
          <p className="mt-1 text-sm text-slate-500">
            Manage payment receiving accounts and SMS forwarding devices.
          </p>
        </div>
        <button
          type="button"
          onClick={() => setReloadKey((value) => value + 1)}
          className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50"
        >
          Refresh
        </button>
      </div>

      {pageError && (
        <div role="alert" className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          {pageError}
        </div>
      )}

      <div className="grid gap-4 sm:grid-cols-2">
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">Receiving accounts</p>
          <p className="mt-2 text-2xl font-bold text-brand-dark">{activeAccounts} <span className="text-sm font-medium text-slate-400">/ {accounts.length} active</span></p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">SMS devices</p>
          <p className="mt-2 text-2xl font-bold text-brand-dark">{activeDevices} <span className="text-sm font-medium text-slate-400">/ {devices.length} active</span></p>
        </div>
      </div>

      <div className="flex gap-2 border-b border-slate-200">
        <button
          type="button"
          onClick={() => setActiveTab('accounts')}
          className={`border-b-2 px-4 py-3 text-sm font-semibold ${
            activeTab === 'accounts'
              ? 'border-blue-600 text-blue-700'
              : 'border-transparent text-slate-500 hover:text-slate-800'
          }`}
        >
          Receiving Accounts ({accounts.length})
        </button>
        <button
          type="button"
          onClick={() => setActiveTab('devices')}
          className={`border-b-2 px-4 py-3 text-sm font-semibold ${
            activeTab === 'devices'
              ? 'border-blue-600 text-blue-700'
              : 'border-transparent text-slate-500 hover:text-slate-800'
          }`}
        >
          SMS Devices ({devices.length})
        </button>
      </div>

      {loading ? (
        <div className="rounded-xl border border-slate-200 bg-white px-6 py-16 text-center text-sm text-slate-500">
          Loading system settings...
        </div>
      ) : activeTab === 'accounts' ? (
        <section className="space-y-4">
          <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
            <div>
              <h2 className="text-lg font-bold text-brand-dark">Receiving accounts</h2>
              <p className="text-sm text-slate-500">Payment destinations shown to customers.</p>
            </div>
            <button
              type="button"
              onClick={openCreateAccount}
              className="rounded-lg bg-blue-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-blue-700"
            >
              Add receiving account
            </button>
          </div>

          {accounts.length === 0 ? (
            <EmptyState message="No receiving accounts have been configured." />
          ) : (
            <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white">
              <table className="min-w-[850px] w-full text-left text-sm">
                <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-500">
                  <tr>
                    <th className="px-4 py-3">Account</th>
                    <th className="px-4 py-3">Payment method</th>
                    <th className="px-4 py-3">Account number</th>
                    <th className="px-4 py-3">Status</th>
                    <th className="px-4 py-3 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {accounts.map((account) => (
                    <tr key={account.id} className="hover:bg-slate-50">
                      <td className="px-4 py-4">
                        <p className="font-semibold text-slate-800">{account.label}</p>
                        <p className="mt-1 text-xs text-slate-500">{account.account_name}</p>
                      </td>
                      <td className="px-4 py-4 text-slate-600">{titleCase(account.method)}</td>
                      <td className="px-4 py-4 font-mono text-xs text-slate-700">{account.account_number}</td>
                      <td className="px-4 py-4"><ActiveBadge active={account.is_active} /></td>
                      <td className="px-4 py-4">
                        <div className="flex justify-end gap-2">
                          <button
                            type="button"
                            onClick={() => openEditAccount(account)}
                            className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-100"
                          >
                            Edit
                          </button>
                          <button
                            type="button"
                            onClick={() => requestAccountToggle(account)}
                            className={`rounded-lg border px-3 py-1.5 text-xs font-semibold ${
                              account.is_active
                                ? 'border-red-200 text-red-700 hover:bg-red-50'
                                : 'border-emerald-200 text-emerald-700 hover:bg-emerald-50'
                            }`}
                          >
                            {account.is_active ? 'Deactivate' : 'Activate'}
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      ) : (
        <section className="space-y-4">
          <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
            <div>
              <h2 className="text-lg font-bold text-brand-dark">SMS forwarding devices</h2>
              <p className="text-sm text-slate-500">Android devices that forward payment notifications.</p>
            </div>
            <button
              type="button"
              onClick={openCreateDevice}
              className="rounded-lg bg-blue-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-blue-700"
            >
              Register device
            </button>
          </div>

          {devices.length === 0 ? (
            <EmptyState message="No SMS devices have been registered." />
          ) : (
            <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white">
              <table className="min-w-[900px] w-full text-left text-sm">
                <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-500">
                  <tr>
                    <th className="px-4 py-3">Device</th>
                    <th className="px-4 py-3">Receiving account</th>
                    <th className="px-4 py-3">Last seen</th>
                    <th className="px-4 py-3">Status</th>
                    <th className="px-4 py-3 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {devices.map((device) => {
                    const linkedAccount = accounts.find(
                      (account) => account.id === device.receiving_account_id,
                    )

                    return (
                      <tr key={device.id} className="hover:bg-slate-50">
                        <td className="px-4 py-4">
                          <p className="font-semibold text-slate-800">{device.name}</p>
                          <p className="mt-1 text-xs text-slate-400">{device.id}</p>
                        </td>
                        <td className="px-4 py-4 text-slate-600">
                          {linkedAccount?.label ?? 'Not linked'}
                        </td>
                        <td className="px-4 py-4 text-xs text-slate-600">{dateTime(device.last_seen_at)}</td>
                        <td className="px-4 py-4"><ActiveBadge active={device.is_active} /></td>
                        <td className="px-4 py-4">
                          <div className="flex justify-end gap-2">
                            <button
                              type="button"
                              onClick={() => openEditDevice(device)}
                              className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-100"
                            >
                              Edit
                            </button>
                            <button
                              type="button"
                              onClick={() => requestDeviceKeyRotation(device)}
                              className="rounded-lg border border-amber-200 px-3 py-1.5 text-xs font-semibold text-amber-700 hover:bg-amber-50"
                            >
                              Rotate key
                            </button>
                            <button
                              type="button"
                              onClick={() => requestDeviceToggle(device)}
                              className={`rounded-lg border px-3 py-1.5 text-xs font-semibold ${
                                device.is_active
                                  ? 'border-red-200 text-red-700 hover:bg-red-50'
                                  : 'border-emerald-200 text-emerald-700 hover:bg-emerald-50'
                              }`}
                            >
                              {device.is_active ? 'Deactivate' : 'Activate'}
                            </button>
                          </div>
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      <div className="rounded-xl border border-blue-100 bg-blue-50 p-4">
        <h3 className="text-sm font-bold text-blue-900">Configuration note</h3>
        <p className="mt-1 text-sm text-blue-800">
          This page manages receiving accounts and SMS devices. Environment-based
          settings such as JWT secrets, order expiry, and automatic verification
          thresholds remain deployment configuration and are not editable here.
        </p>
      </div>

      {modal && (
        <ModalWindow
          title={
            modal === 'create-account' ? 'Add receiving account'
              : modal === 'edit-account' ? 'Edit receiving account'
                : modal === 'create-device' ? 'Register SMS device'
                  : 'Edit SMS device'
          }
          onClose={closeModal}
        >
          {modal === 'create-account' || modal === 'edit-account' ? (
            <form onSubmit={(event) => void submitAccount(event)} className="space-y-4">
              {modal === 'create-account' && (
                <label className={labelClass}>
                  Payment method
                  <select
                    value={accountForm.method}
                    onChange={(event) => setAccountForm({ ...accountForm, method: event.target.value as PaymentMethod })}
                    className={inputClass}
                  >
                    {paymentMethods.map((method) => (
                      <option key={method} value={method}>{titleCase(method)}</option>
                    ))}
                  </select>
                </label>
              )}

              {modal === 'edit-account' && (
                <p className="rounded-lg bg-slate-50 px-3 py-2 text-xs text-slate-600">
                  Payment method: <strong>{titleCase(accountForm.method)}</strong>.
                  It cannot be changed after account creation.
                </p>
              )}

              <label className={labelClass}>
                Account label
                <input
                  required
                  maxLength={100}
                  value={accountForm.label}
                  onChange={(event) => setAccountForm({ ...accountForm, label: event.target.value })}
                  className={inputClass}
                  placeholder="e.g. Main Telebirr account"
                />
              </label>

              <label className={labelClass}>
                Account holder name
                <input
                  required
                  maxLength={150}
                  value={accountForm.account_name}
                  onChange={(event) => setAccountForm({ ...accountForm, account_name: event.target.value })}
                  className={inputClass}
                />
              </label>

              <label className={labelClass}>
                Account number
                <input
                  required
                  maxLength={50}
                  value={accountForm.account_number}
                  onChange={(event) => setAccountForm({ ...accountForm, account_number: event.target.value })}
                  className={inputClass}
                />
              </label>

              <label className={labelClass}>
                Payment instructions (optional)
                <textarea
                  rows={3}
                  value={accountForm.instructions}
                  onChange={(event) => setAccountForm({ ...accountForm, instructions: event.target.value })}
                  className={inputClass}
                />
              </label>

              {modal === 'edit-account' && (
                <label className="flex items-center gap-2 text-sm text-slate-700">
                  <input
                    type="checkbox"
                    checked={accountForm.is_active}
                    onChange={(event) => setAccountForm({ ...accountForm, is_active: event.target.checked })}
                    className="h-4 w-4 rounded border-slate-300"
                  />
                  Account is active
                </label>
              )}

              {modalError && <p role="alert" className="text-sm text-red-600">{modalError}</p>}

              <div className="flex justify-end gap-2 border-t border-slate-100 pt-4">
                <button type="button" onClick={closeModal} className="rounded-lg border border-slate-300 px-4 py-2 text-sm font-semibold text-slate-700">
                  Cancel
                </button>
                <button disabled={saving} type="submit" className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-50">
                  {saving ? 'Saving...' : 'Save account'}
                </button>
              </div>
            </form>
          ) : (
            <form onSubmit={(event) => void submitDevice(event)} className="space-y-4">
              <label className={labelClass}>
                Device name
                <input
                  required
                  maxLength={100}
                  value={deviceForm.name}
                  onChange={(event) => setDeviceForm({ ...deviceForm, name: event.target.value })}
                  className={inputClass}
                  placeholder="e.g. Payment phone 1"
                />
              </label>

              <label className={labelClass}>
                Receiving account (optional)
                <select
                  value={deviceForm.receiving_account_id}
                  onChange={(event) => setDeviceForm({ ...deviceForm, receiving_account_id: event.target.value })}
                  className={inputClass}
                >
                  <option value="">No linked account</option>
                  {accounts.map((account) => (
                    <option key={account.id} value={account.id}>
                      {account.label} — {titleCase(account.method)}
                      {!account.is_active ? ' (Inactive)' : ''}
                    </option>
                  ))}
                </select>
              </label>

              {modal === 'edit-device' && (
                <label className="flex items-center gap-2 text-sm text-slate-700">
                  <input
                    type="checkbox"
                    checked={deviceForm.is_active}
                    onChange={(event) => setDeviceForm({ ...deviceForm, is_active: event.target.checked })}
                    className="h-4 w-4 rounded border-slate-300"
                  />
                  Device is active
                </label>
              )}

              {modal === 'create-device' && (
                <p className="rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-800">
                  A new API key will be generated after registration. Copy and securely
                  configure it on the Android device; it will not be displayed again.
                </p>
              )}

              {modalError && <p role="alert" className="text-sm text-red-600">{modalError}</p>}

              <div className="flex justify-end gap-2 border-t border-slate-100 pt-4">
                <button type="button" onClick={closeModal} className="rounded-lg border border-slate-300 px-4 py-2 text-sm font-semibold text-slate-700">
                  Cancel
                </button>
                <button disabled={saving} type="submit" className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-50">
                  {saving ? 'Saving...' : 'Save device'}
                </button>
              </div>
            </form>
          )}
        </ModalWindow>
      )}

      {pendingConfirmation && (
        <ModalWindow
          title={
            pendingConfirmation.kind === 'rotate-key'
              ? 'Rotate device API key'
              : `${pendingConfirmation.action === 'activate' ? 'Activate' : 'Deactivate'} ${
                  pendingConfirmation.kind === 'account' ? 'receiving account' : 'SMS device'
                }`
          }
          onClose={() => {
            if (!confirmationSaving) setPendingConfirmation(null)
          }}
        >
          <div className="space-y-4">
            {pendingConfirmation.kind === 'rotate-key' ? (
              <>
                <p className="text-sm text-slate-700">
                  Rotate the API key for "{pendingConfirmation.item.name}"?
                </p>
                <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900">
                  The current key will stop working immediately. The new key
                  will only be shown once, so save it securely when it appears.
                </div>
              </>
            ) : (
              <p className="text-sm text-slate-700">
                Are you sure you want to {pendingConfirmation.action} "
                {pendingConfirmation.kind === 'account'
                  ? pendingConfirmation.item.label
                  : pendingConfirmation.item.name}
                "?
              </p>
            )}

            {confirmationError && (
              <div
                role="alert"
                className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700"
              >
                {confirmationError}
              </div>
            )}

            <div className="flex justify-end gap-2 border-t border-slate-100 pt-4">
              <button
                type="button"
                disabled={confirmationSaving}
                onClick={() => setPendingConfirmation(null)}
                className="rounded-lg border border-slate-300 px-4 py-2 text-sm disabled:opacity-50"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={confirmationSaving}
                onClick={() => void confirmPendingAction()}
                className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50"
              >
                {confirmationSaving
                  ? 'Please wait...'
                  : pendingConfirmation.kind === 'rotate-key'
                    ? 'Confirm rotation'
                    : `Confirm ${pendingConfirmation.action}`}
              </button>
            </div>
          </div>
        </ModalWindow>
      )}

      {newDeviceKey && (
        <ModalWindow title="New device API key" onClose={closeKeyModal}>
          <div className="space-y-4">
            <div className="rounded-lg border border-amber-200 bg-amber-50 p-4">
              <p className="text-sm font-bold text-amber-900">Copy this key now</p>
              <p className="mt-1 text-xs text-amber-800">
                This key is displayed only once. Store it securely and configure
                the Android device. Closing this window clears it from the page.
              </p>
            </div>

            <div className="break-all rounded-lg border border-slate-300 bg-slate-50 p-4 font-mono text-sm text-slate-800">
              {newDeviceKey}
            </div>

            <div className="flex flex-col justify-end gap-2 sm:flex-row">
              <button
                type="button"
                onClick={() => void copyDeviceKey()}
                className="rounded-lg border border-slate-300 px-4 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50"
              >
                {keyCopied ? 'Copied' : 'Copy API key'}
              </button>
              <button
                type="button"
                onClick={closeKeyModal}
                className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-700"
              >
                I have saved the key
              </button>
            </div>
          </div>
        </ModalWindow>
      )}
    </div>
  )
}
