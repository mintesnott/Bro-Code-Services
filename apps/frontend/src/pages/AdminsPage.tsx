import { useEffect, useMemo, useState, type FormEvent, type ReactNode } from 'react'
import { Navigate } from 'react-router-dom'
import { apiRequest } from '../api/client'
import { useAuth } from '../auth/useAuth'
import type { AdminRole } from '../types/auth'

interface AdminUser {
  id: string
  email: string
  full_name: string
  role: AdminRole
  is_active: boolean
}

type ModalType = 'create' | 'edit' | 'reset' | null

const roles: AdminRole[] = ['super_admin', 'admin', 'support']

const roleLabels: Record<AdminRole, string> = {
  super_admin: 'Super Admin',
  admin: 'Admin',
  support: 'Support',
}

const inputClass =
  'mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2.5 text-sm outline-none focus:border-blue-500 focus:ring-2 focus:ring-blue-100'

const labelClass = 'block text-xs font-semibold text-slate-600'

function Modal({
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

function ActiveBadge({ active }: { active: boolean }) {
  return (
    <span className={`rounded-full px-2.5 py-1 text-[11px] font-semibold ${
      active
        ? 'bg-green-50 text-green-700'
        : 'bg-slate-100 text-slate-500'
    }`}>
      {active ? 'Active' : 'Inactive'}
    </span>
  )
}

function RoleBadge({ role }: { role: AdminRole }) {
  return (
    <span className="rounded-full bg-blue-50 px-2.5 py-1 text-[11px] font-semibold text-blue-700">
      {roleLabels[role]}
    </span>
  )
}

export default function AdminsPage() {
  const { admin: currentAdmin, token } = useAuth()

  const [admins, setAdmins] = useState<AdminUser[]>([])
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [pageError, setPageError] = useState('')
  const [modalError, setModalError] = useState('')
  const [search, setSearch] = useState('')
  const [reloadKey, setReloadKey] = useState(0)

  const [modal, setModal] = useState<ModalType>(null)
  const [selectedAdmin, setSelectedAdmin] = useState<AdminUser | null>(null)

  const [createForm, setCreateForm] = useState({
    email: '',
    full_name: '',
    password: '',
    role: 'admin' as AdminRole,
  })

  const [editForm, setEditForm] = useState({
    full_name: '',
    role: 'admin' as AdminRole,
    is_active: true,
  })

  const [newPassword, setNewPassword] = useState('')

  useEffect(() => {
    let active = true

    async function loadAdmins() {
      if (!token) return

      setLoading(true)
      setPageError('')

      try {
        const result = await apiRequest<AdminUser[]>('/admin/users', {}, token)

        if (active) setAdmins(result)
      } catch (error) {
        if (active) {
          setPageError(
            error instanceof Error ? error.message : 'Unable to load admin accounts.',
          )
        }
      } finally {
        if (active) setLoading(false)
      }
    }

    void loadAdmins()

    return () => {
      active = false
    }
  }, [token, reloadKey])

  const filteredAdmins = useMemo(() => {
    const query = search.trim().toLowerCase()

    return admins.filter((item) =>
      !query ||
      item.full_name.toLowerCase().includes(query) ||
      item.email.toLowerCase().includes(query) ||
      roleLabels[item.role].toLowerCase().includes(query),
    )
  }, [admins, search])

  const activeSuperAdmins = admins.filter(
    (item) => item.role === 'super_admin' && item.is_active,
  ).length

  const activeCount = admins.filter((item) => item.is_active).length

  function closeModal() {
    setModal(null)
    setSelectedAdmin(null)
    setModalError('')
    setNewPassword('')
  }

  function openCreate() {
    setCreateForm({
      email: '',
      full_name: '',
      password: '',
      role: 'admin',
    })
    setModalError('')
    setModal('create')
  }

  function openEdit(item: AdminUser) {
    setSelectedAdmin(item)
    setEditForm({
      full_name: item.full_name,
      role: item.role,
      is_active: item.is_active,
    })
    setModalError('')
    setModal('edit')
  }

  function openReset(item: AdminUser) {
    setSelectedAdmin(item)
    setNewPassword('')
    setModalError('')
    setModal('reset')
  }

  async function createAdmin(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!token) return

    setSaving(true)
    setModalError('')

    try {
      await apiRequest<AdminUser>(
        '/admin/users',
        {
          method: 'POST',
          body: JSON.stringify({
            email: createForm.email.trim().toLowerCase(),
            full_name: createForm.full_name.trim(),
            password: createForm.password,
            role: createForm.role,
          }),
        },
        token,
      )

      closeModal()
      setReloadKey((value) => value + 1)
    } catch (error) {
      setModalError(
        error instanceof Error ? error.message : 'Unable to create admin account.',
      )
    } finally {
      setSaving(false)
    }
  }

  async function updateAdmin(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!token || !selectedAdmin) return

    const isOwnAccount = selectedAdmin.id === currentAdmin?.id

    const payload = isOwnAccount
      ? { full_name: editForm.full_name.trim() }
      : {
          full_name: editForm.full_name.trim(),
          role: editForm.role,
          is_active: editForm.is_active,
        }

    setSaving(true)
    setModalError('')

    try {
      await apiRequest<AdminUser>(
        `/admin/users/${selectedAdmin.id}`,
        {
          method: 'PATCH',
          body: JSON.stringify(payload),
        },
        token,
      )

      closeModal()
      setReloadKey((value) => value + 1)
    } catch (error) {
      setModalError(
        error instanceof Error ? error.message : 'Unable to update admin account.',
      )
    } finally {
      setSaving(false)
    }
  }

  async function resetPassword(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!token || !selectedAdmin) return

    setSaving(true)
    setModalError('')

    try {
      await apiRequest<void>(
        `/admin/users/${selectedAdmin.id}/reset-password`,
        {
          method: 'POST',
          body: JSON.stringify({ new_password: newPassword }),
        },
        token,
      )

      closeModal()
      setPageError('')
      window.alert('Password reset successfully. Existing sessions for this account have been invalidated.')
    } catch (error) {
      setModalError(
        error instanceof Error ? error.message : 'Unable to reset password.',
      )
    } finally {
      setSaving(false)
    }
  }

  async function toggleActive(item: AdminUser) {
    if (!token) return

    const isOwnAccount = item.id === currentAdmin?.id

    if (isOwnAccount) {
      window.alert('You cannot change your own active status.')
      return
    }

    if (
      item.role === 'super_admin' &&
      item.is_active &&
      activeSuperAdmins <= 1
    ) {
      window.alert('You cannot deactivate the last active Super Admin.')
      return
    }

    const nextStatus = !item.is_active
    const action = nextStatus ? 'activate' : 'deactivate'

    if (!window.confirm(`Are you sure you want to ${action} ${item.full_name}?`)) {
      return
    }

    setPageError('')

    try {
      await apiRequest<AdminUser>(
        `/admin/users/${item.id}`,
        {
          method: 'PATCH',
          body: JSON.stringify({ is_active: nextStatus }),
        },
        token,
      )

      setReloadKey((value) => value + 1)
    } catch (error) {
      setPageError(
        error instanceof Error ? error.message : 'Unable to change account status.',
      )
    }
  }

  if (currentAdmin?.role !== 'super_admin') {
    return <Navigate to="/dashboard" replace />
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <h2 className="text-2xl font-bold text-brand-dark">Admin Management</h2>
          <p className="mt-1 text-sm text-slate-500">
            Create and manage administrator accounts and access.
          </p>
        </div>

        <button
          type="button"
          onClick={openCreate}
          className="rounded-lg bg-brand px-4 py-2.5 text-sm font-semibold text-white transition hover:opacity-90"
        >
          + Create admin
        </button>
      </div>

      <div className="grid gap-4 sm:grid-cols-3">
        <div className="rounded-xl border border-slate-200 bg-white p-5">
          <p className="text-xs font-semibold text-slate-500">Total accounts</p>
          <p className="mt-2 text-2xl font-bold text-brand-dark">{admins.length}</p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-5">
          <p className="text-xs font-semibold text-slate-500">Active accounts</p>
          <p className="mt-2 text-2xl font-bold text-green-700">{activeCount}</p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-5">
          <p className="text-xs font-semibold text-slate-500">Active Super Admins</p>
          <p className="mt-2 text-2xl font-bold text-blue-700">{activeSuperAdmins}</p>
        </div>
      </div>

      {pageError && (
        <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          {pageError}
        </div>
      )}

      <div className="rounded-xl border border-slate-200 bg-white">
        <div className="flex flex-col gap-3 border-b border-slate-200 p-4 sm:flex-row sm:items-center sm:justify-between">
          <h3 className="font-bold text-brand-dark">Administrator accounts</h3>
          <input
            type="search"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Search name, email, or role..."
            className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm outline-none focus:border-blue-500 sm:max-w-xs"
          />
        </div>

        {loading ? (
          <div className="p-10 text-center text-sm text-slate-500">
            Loading admin accounts...
          </div>
        ) : filteredAdmins.length === 0 ? (
          <div className="p-10 text-center text-sm text-slate-500">
            No admin accounts found.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[760px] text-left text-sm">
              <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-500">
                <tr>
                  <th className="px-5 py-3">Administrator</th>
                  <th className="px-5 py-3">Role</th>
                  <th className="px-5 py-3">Status</th>
                  <th className="px-5 py-3">Account</th>
                  <th className="px-5 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {filteredAdmins.map((item) => {
                  const isOwnAccount = item.id === currentAdmin?.id
                  const isLastActiveSuperAdmin =
                    item.role === 'super_admin' &&
                    item.is_active &&
                    activeSuperAdmins <= 1

                  return (
                    <tr key={item.id} className="hover:bg-slate-50/70">
                      <td className="px-5 py-4">
                        <p className="font-semibold text-slate-800">
                          {item.full_name}
                          {isOwnAccount && (
                            <span className="ml-2 text-[10px] font-semibold text-blue-600">
                              YOU
                            </span>
                          )}
                        </p>
                        <p className="mt-1 text-xs text-slate-500">{item.email}</p>
                      </td>
                      <td className="px-5 py-4">
                        <RoleBadge role={item.role} />
                      </td>
                      <td className="px-5 py-4">
                        <ActiveBadge active={item.is_active} />
                      </td>
                      <td className="px-5 py-4 text-xs text-slate-500">
                        {isOwnAccount ? 'Current account' : 'Managed account'}
                      </td>
                      <td className="px-5 py-4">
                        <div className="flex justify-end gap-2">
                          <button
                            type="button"
                            onClick={() => openEdit(item)}
                            className="rounded-md border border-slate-200 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-100"
                          >
                            Edit
                          </button>

                          {!isOwnAccount && (
                            <>
                              <button
                                type="button"
                                onClick={() => openReset(item)}
                                className="rounded-md border border-blue-200 px-3 py-1.5 text-xs font-semibold text-blue-700 hover:bg-blue-50"
                              >
                                Reset password
                              </button>
                              <button
                                type="button"
                                onClick={() => void toggleActive(item)}
                                disabled={isLastActiveSuperAdmin}
                                title={
                                  isLastActiveSuperAdmin
                                    ? 'Cannot deactivate the last active Super Admin'
                                    : undefined
                                }
                                className="rounded-md border border-slate-200 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-40"
                              >
                                {item.is_active ? 'Deactivate' : 'Activate'}
                              </button>
                            </>
                          )}
                        </div>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {modal === 'create' && (
        <Modal title="Create admin account" onClose={closeModal}>
          <form onSubmit={createAdmin} className="space-y-4">
            <div>
              <label className={labelClass}>Full name</label>
              <input
                required
                maxLength={150}
                value={createForm.full_name}
                onChange={(event) =>
                  setCreateForm({ ...createForm, full_name: event.target.value })
                }
                className={inputClass}
              />
            </div>

            <div>
              <label className={labelClass}>Email address</label>
              <input
                required
                type="email"
                value={createForm.email}
                onChange={(event) =>
                  setCreateForm({ ...createForm, email: event.target.value })
                }
                className={inputClass}
              />
            </div>

            <div>
              <label className={labelClass}>Initial password</label>
              <input
                required
                type="password"
                minLength={10}
                maxLength={128}
                autoComplete="new-password"
                value={createForm.password}
                onChange={(event) =>
                  setCreateForm({ ...createForm, password: event.target.value })
                }
                className={inputClass}
              />
              <p className="mt-1 text-[11px] text-slate-400">
                Must contain at least 10 characters.
              </p>
            </div>

            <div>
              <label className={labelClass}>Role</label>
              <select
                value={createForm.role}
                onChange={(event) =>
                  setCreateForm({
                    ...createForm,
                    role: event.target.value as AdminRole,
                  })
                }
                className={inputClass}
              >
                {roles.map((role) => (
                  <option key={role} value={role}>{roleLabels[role]}</option>
                ))}
              </select>
            </div>

            {modalError && <p className="text-sm text-red-600">{modalError}</p>}

            <div className="flex justify-end gap-3 border-t border-slate-100 pt-4">
              <button type="button" onClick={closeModal} className="rounded-lg border border-slate-200 px-4 py-2 text-sm">
                Cancel
              </button>
              <button disabled={saving} className="rounded-lg bg-brand px-4 py-2 text-sm font-semibold text-white disabled:opacity-50">
                {saving ? 'Creating...' : 'Create account'}
              </button>
            </div>
          </form>
        </Modal>
      )}

      {modal === 'edit' && selectedAdmin && (
        <Modal title="Edit admin account" onClose={closeModal}>
          <form onSubmit={updateAdmin} className="space-y-4">
            <div className="rounded-lg bg-slate-50 p-3">
              <p className="text-xs text-slate-500">Account email</p>
              <p className="mt-1 text-sm font-semibold text-slate-800">
                {selectedAdmin.email}
              </p>
            </div>

            <div>
              <label className={labelClass}>Full name</label>
              <input
                required
                maxLength={150}
                value={editForm.full_name}
                onChange={(event) =>
                  setEditForm({ ...editForm, full_name: event.target.value })
                }
                className={inputClass}
              />
            </div>

            {selectedAdmin.id === currentAdmin?.id ? (
              <p className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-800">
                You can update your name here, but you cannot change your own role or account status.
              </p>
            ) : (
              <>
                <div>
                  <label className={labelClass}>Role</label>
                  <select
                    value={editForm.role}
                    onChange={(event) =>
                      setEditForm({
                        ...editForm,
                        role: event.target.value as AdminRole,
                      })
                    }
                    className={inputClass}
                  >
                    {roles.map((role) => (
                      <option key={role} value={role}>{roleLabels[role]}</option>
                    ))}
                  </select>
                </div>

                <label className="flex items-center gap-3 rounded-lg border border-slate-200 p-3">
                  <input
                    type="checkbox"
                    checked={editForm.is_active}
                    onChange={(event) =>
                      setEditForm({ ...editForm, is_active: event.target.checked })
                    }
                    disabled={
                      selectedAdmin.role === 'super_admin' &&
                      selectedAdmin.is_active &&
                      activeSuperAdmins <= 1
                    }
                    className="size-4"
                  />
                  <span>
                    <span className="block text-sm font-semibold text-slate-700">
                      Active account
                    </span>
                    <span className="block text-xs text-slate-500">
                      Inactive accounts cannot sign in.
                    </span>
                  </span>
                </label>

                {selectedAdmin.role === 'super_admin' &&
                  selectedAdmin.is_active &&
                  activeSuperAdmins <= 1 && (
                    <p className="text-xs text-amber-700">
                      This is the last active Super Admin. Another active Super Admin must exist before this account can be demoted or deactivated.
                    </p>
                  )}
              </>
            )}

            {modalError && <p className="text-sm text-red-600">{modalError}</p>}

            <div className="flex justify-end gap-3 border-t border-slate-100 pt-4">
              <button type="button" onClick={closeModal} className="rounded-lg border border-slate-200 px-4 py-2 text-sm">
                Cancel
              </button>
              <button disabled={saving} className="rounded-lg bg-brand px-4 py-2 text-sm font-semibold text-white disabled:opacity-50">
                {saving ? 'Saving...' : 'Save changes'}
              </button>
            </div>
          </form>
        </Modal>
      )}

      {modal === 'reset' && selectedAdmin && (
        <Modal title="Reset admin password" onClose={closeModal}>
          <form onSubmit={resetPassword} className="space-y-4">
            <div className="rounded-lg bg-slate-50 p-3">
              <p className="text-xs text-slate-500">Reset password for</p>
              <p className="mt-1 text-sm font-semibold text-slate-800">
                {selectedAdmin.full_name}
              </p>
              <p className="text-xs text-slate-500">{selectedAdmin.email}</p>
            </div>

            <div>
              <label className={labelClass}>New password</label>
              <input
                required
                type="password"
                minLength={10}
                maxLength={128}
                autoComplete="new-password"
                value={newPassword}
                onChange={(event) => setNewPassword(event.target.value)}
                className={inputClass}
              />
              <p className="mt-1 text-[11px] text-slate-400">
                Must contain at least 10 characters.
              </p>
            </div>

            <p className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-800">
              This will invalidate all existing sessions for this account. The administrator must sign in again with the new password.
            </p>

            {modalError && <p className="text-sm text-red-600">{modalError}</p>}

            <div className="flex justify-end gap-3 border-t border-slate-100 pt-4">
              <button type="button" onClick={closeModal} className="rounded-lg border border-slate-200 px-4 py-2 text-sm">
                Cancel
              </button>
              <button disabled={saving} className="rounded-lg bg-brand px-4 py-2 text-sm font-semibold text-white disabled:opacity-50">
                {saving ? 'Resetting...' : 'Reset password'}
              </button>
            </div>
          </form>
        </Modal>
      )}
    </div>
  )
}
