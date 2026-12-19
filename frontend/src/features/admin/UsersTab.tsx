import { zodResolver } from '@hookform/resolvers/zod'
import { UserPlus } from 'lucide-react'
import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { useTranslation } from 'react-i18next'
import { z } from 'zod'
import { EmptyState, ErrorState, Loading } from '@/components/feedback'
import { Button } from '@/components/ui/button'
import { Dialog } from '@/components/ui/dialog'
import { Field, Input, Select } from '@/components/ui/field'
import { useAuth } from '@/features/auth/store'
import type { AdminUser, Role } from '@/lib/api/types'
import { cn } from '@/lib/cn'
import {
  useAllCamps,
  useOrganizations,
  useUserActions,
  useUsers,
  type UserFilters,
} from './queries'

const ROLES: Role[] = ['coordinator', 'camp_manager', 'volunteer', 'admin']

const schema = z.object({
  name: z.string().trim().min(2, 'admin.errors.name'),
  phone: z.string().trim().min(10, 'admin.errors.phone'),
  email: z.string().trim(),
  password: z.string().min(8, 'admin.errors.password'),
  role: z.enum(['coordinator', 'camp_manager', 'volunteer', 'admin']),
  organization_id: z.string(),
  camp_id: z.string(),
})
type NewUser = z.infer<typeof schema>

export function UsersTab() {
  const { t } = useTranslation()
  const me = useAuth((s) => s.user)
  const [filters, setFilters] = useState<UserFilters>({ q: '', role: '', active: '' })
  const users = useUsers(filters)
  const { update } = useUserActions()
  const [adding, setAdding] = useState(false)
  const [resetting, setResetting] = useState<AdminUser | null>(null)

  return (
    <section aria-labelledby="users-heading" className="space-y-4">
      <div className="flex flex-wrap items-end gap-3">
        <h2 id="users-heading" className="sr-only">
          {t('admin.tabs.users')}
        </h2>
        <label className="text-sm">
          {t('common.search')}
          <Input
            className="mt-1 w-56"
            placeholder={t('admin.searchPlaceholder')}
            value={filters.q}
            onChange={(e) => setFilters({ ...filters, q: e.target.value })}
          />
        </label>
        <label className="text-sm">
          {t('common.role')}
          <Select
            className="mt-1 w-44"
            value={filters.role}
            onChange={(e) =>
              setFilters({ ...filters, role: e.target.value as UserFilters['role'] })
            }
          >
            <option value="">{t('common.all')}</option>
            {ROLES.map((role) => (
              <option key={role} value={role}>
                {t(`role.${role}`)}
              </option>
            ))}
          </Select>
        </label>
        <label className="text-sm">
          {t('admin.state')}
          <Select
            className="mt-1 w-40"
            value={filters.active}
            onChange={(e) =>
              setFilters({ ...filters, active: e.target.value as UserFilters['active'] })
            }
          >
            <option value="">{t('common.all')}</option>
            <option value="true">{t('admin.active')}</option>
            <option value="false">{t('admin.inactive')}</option>
          </Select>
        </label>
        <Button className="ml-auto" onClick={() => setAdding(true)}>
          <UserPlus aria-hidden className="size-4" />
          {t('admin.addUser')}
        </Button>
      </div>

      {update.isError && (
        <p role="alert" className="text-sm text-danger-ink">
          {update.error.message}
        </p>
      )}

      {users.isPending ? (
        <Loading />
      ) : users.isError ? (
        <ErrorState message={users.error.message} onRetry={() => void users.refetch()} />
      ) : users.data.length === 0 ? (
        <EmptyState title={t('admin.noUsers')} />
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[56rem] text-sm">
            <thead>
              <tr className="text-left text-xs text-dim">
                {[
                  'common.name',
                  'common.role',
                  'admin.camp',
                  'admin.organization',
                  'admin.state',
                ].map((key) => (
                  <th key={key} scope="col" className="px-2 py-2 font-medium">
                    {t(key)}
                  </th>
                ))}
                <th scope="col" className="px-2 py-2">
                  <span className="sr-only">{t('admin.actions')}</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {users.data.map((user) => (
                <UserRow
                  key={user.id}
                  user={user}
                  self={user.id === me?.id}
                  onReset={() => setResetting(user)}
                />
              ))}
            </tbody>
          </table>
        </div>
      )}

      <AddUser open={adding} onClose={() => setAdding(false)} />
      <ResetPassword user={resetting} onClose={() => setResetting(null)} />
    </section>
  )
}

function UserRow({ user, self, onReset }: { user: AdminUser; self: boolean; onReset: () => void }) {
  const { t } = useTranslation()
  const { update } = useUserActions()
  const orgs = useOrganizations()
  const camps = useAllCamps()
  const change = (body: Parameters<typeof update.mutate>[0]['body']) =>
    update.mutate({ id: user.id, body })

  return (
    <tr className={cn('border-t border-line align-top', !user.is_active && 'opacity-60')}>
      <th scope="row" className="px-2 py-2 text-left font-normal">
        <span className="block font-medium">{user.name}</span>
        <span className="num block text-xs text-dim">{user.phone}</span>
        {user.email && <span className="block text-xs text-dim">{user.email}</span>}
      </th>
      <td className="px-2 py-2">
        <Select
          aria-label={t('admin.roleOf', { name: user.name })}
          value={user.role}
          disabled={self}
          title={self ? t('admin.notYourself') : undefined}
          onChange={(e) => change({ role: e.target.value as Role })}
        >
          {ROLES.map((role) => (
            <option key={role} value={role}>
              {t(`role.${role}`)}
            </option>
          ))}
        </Select>
      </td>
      <td className="px-2 py-2">
        {user.role === 'camp_manager' ? (
          <Select
            aria-label={t('admin.campOf', { name: user.name })}
            value={user.camp_id ?? ''}
            onChange={(e) => change({ camp_id: e.target.value || null })}
          >
            <option value="">{t('admin.noCamp')}</option>
            {camps.data?.map((camp) => (
              <option key={camp.id} value={camp.id}>
                {camp.name}
              </option>
            ))}
          </Select>
        ) : (
          <span className="text-dim">–</span>
        )}
      </td>
      <td className="px-2 py-2">
        <Select
          aria-label={t('admin.organizationOf', { name: user.name })}
          value={user.organization_id ?? ''}
          onChange={(e) => change({ organization_id: e.target.value || null })}
        >
          <option value="">{t('common.none')}</option>
          {orgs.data?.map((org) => (
            <option key={org.id} value={org.id}>
              {org.name}
            </option>
          ))}
        </Select>
      </td>
      <td className="px-2 py-2">
        <label className="flex items-center gap-2">
          <input
            type="checkbox"
            className="size-4"
            checked={user.is_active}
            disabled={self}
            title={self ? t('admin.notYourself') : undefined}
            onChange={(e) => change({ is_active: e.target.checked })}
          />
          {user.is_active ? t('admin.active') : t('admin.inactive')}
        </label>
      </td>
      <td className="px-2 py-2 text-right">
        <Button variant="outline" size="sm" onClick={onReset}>
          {t('admin.resetPassword')}
        </Button>
      </td>
    </tr>
  )
}

function AddUser({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { t } = useTranslation()
  const { create } = useUserActions()
  const orgs = useOrganizations()
  const camps = useAllCamps()
  const form = useForm<NewUser>({
    resolver: zodResolver(schema),
    defaultValues: {
      name: '',
      phone: '',
      email: '',
      password: '',
      role: 'coordinator',
      organization_id: '',
      camp_id: '',
    },
  })
  const role = form.watch('role')
  const { errors } = form.formState
  const message = (key?: string) => (key ? t(key) : undefined)

  const submit = form.handleSubmit((values) =>
    create.mutate(
      {
        name: values.name,
        phone: values.phone,
        email: values.email || null,
        password: values.password,
        role: values.role,
        organization_id: values.organization_id || null,
        camp_id: values.role === 'camp_manager' && values.camp_id ? values.camp_id : null,
      },
      {
        onSuccess: () => {
          form.reset()
          onClose()
        },
      },
    ),
  )

  return (
    <Dialog open={open} onClose={onClose} title={t('admin.addUser')}>
      <form onSubmit={submit} noValidate className="space-y-3 overflow-y-auto p-4">
        <Field label={t('common.name')} error={message(errors.name?.message)}>
          {(a11y) => <Input {...a11y} autoComplete="off" {...form.register('name')} />}
        </Field>
        <Field
          label={t('common.phone')}
          error={message(errors.phone?.message)}
          hint="+91 90000 00000"
        >
          {(a11y) => <Input {...a11y} inputMode="tel" {...form.register('phone')} />}
        </Field>
        <Field label={t('admin.emailOptional')}>
          {(a11y) => <Input {...a11y} type="email" {...form.register('email')} />}
        </Field>
        <Field
          label={t('admin.startPassword')}
          error={message(errors.password?.message)}
          hint={t('admin.passwordHint')}
        >
          {(a11y) => (
            <Input
              {...a11y}
              type="text"
              autoComplete="new-password"
              {...form.register('password')}
            />
          )}
        </Field>
        <Field label={t('common.role')}>
          {(a11y) => (
            <Select {...a11y} {...form.register('role')}>
              {ROLES.map((r) => (
                <option key={r} value={r}>
                  {t(`role.${r}`)}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label={t('admin.organization')}>
          {(a11y) => (
            <Select {...a11y} {...form.register('organization_id')}>
              <option value="">{t('common.none')}</option>
              {orgs.data?.map((org) => (
                <option key={org.id} value={org.id}>
                  {org.name}
                </option>
              ))}
            </Select>
          )}
        </Field>
        {role === 'camp_manager' && (
          <Field label={t('admin.camp')}>
            {(a11y) => (
              <Select {...a11y} {...form.register('camp_id')}>
                <option value="">{t('admin.noCamp')}</option>
                {camps.data?.map((camp) => (
                  <option key={camp.id} value={camp.id}>
                    {camp.name}
                  </option>
                ))}
              </Select>
            )}
          </Field>
        )}
        {create.isError && (
          <p role="alert" className="text-sm text-danger-ink">
            {create.error.message}
          </p>
        )}
        <div className="flex justify-end gap-2 pt-2">
          <Button variant="ghost" onClick={onClose}>
            {t('common.cancel')}
          </Button>
          <Button type="submit" disabled={create.isPending}>
            {t('admin.create')}
          </Button>
        </div>
      </form>
    </Dialog>
  )
}

function ResetPassword({ user, onClose }: { user: AdminUser | null; onClose: () => void }) {
  const { t } = useTranslation()
  const { update } = useUserActions()
  const [password, setPassword] = useState('')
  const valid = password.length >= 8
  return (
    <Dialog
      open={user !== null}
      onClose={() => {
        setPassword('')
        onClose()
      }}
      title={t('admin.resetFor', { name: user?.name ?? '' })}
    >
      <form
        className="space-y-3 p-4"
        onSubmit={(event) => {
          event.preventDefault()
          if (!user || !valid) return
          update.mutate(
            { id: user.id, body: { password } },
            {
              onSuccess: () => {
                setPassword('')
                onClose()
              },
            },
          )
        }}
      >
        <Field label={t('admin.newPassword')} hint={t('admin.resetHint')}>
          {(a11y) => (
            <Input
              {...a11y}
              type="text"
              autoComplete="new-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          )}
        </Field>
        {update.isError && (
          <p role="alert" className="text-sm text-danger-ink">
            {update.error.message}
          </p>
        )}
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>
            {t('common.cancel')}
          </Button>
          <Button type="submit" disabled={!valid || update.isPending}>
            {t('admin.resetPassword')}
          </Button>
        </div>
      </form>
    </Dialog>
  )
}
