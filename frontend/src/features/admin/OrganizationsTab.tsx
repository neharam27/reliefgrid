import { Check, Pencil, X } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { EmptyState, ErrorState, Loading } from '@/components/feedback'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/field'
import { formatNumber } from '@/lib/format'
import { useOrganizationActions, useOrganizations } from './queries'

export function OrganizationsTab() {
  const { t } = useTranslation()
  const orgs = useOrganizations()
  const { create, rename } = useOrganizationActions()
  const [name, setName] = useState('')
  const [editing, setEditing] = useState<{ id: string; name: string } | null>(null)

  return (
    <section aria-labelledby="orgs-heading" className="max-w-2xl space-y-4">
      <h2 id="orgs-heading" className="sr-only">
        {t('admin.tabs.organizations')}
      </h2>
      <form
        className="flex items-end gap-2"
        onSubmit={(event) => {
          event.preventDefault()
          if (name.trim().length >= 2) create.mutate(name.trim(), { onSuccess: () => setName('') })
        }}
      >
        <label className="flex-1 text-sm">
          {t('admin.newOrganization')}
          <Input className="mt-1" value={name} onChange={(e) => setName(e.target.value)} />
        </label>
        <Button type="submit" disabled={name.trim().length < 2 || create.isPending}>
          {t('common.add')}
        </Button>
      </form>
      {(create.isError || rename.isError) && (
        <p role="alert" className="text-sm text-danger-ink">
          {(create.error ?? rename.error)?.message}
        </p>
      )}

      {orgs.isPending ? (
        <Loading />
      ) : orgs.isError ? (
        <ErrorState message={orgs.error.message} onRetry={() => void orgs.refetch()} />
      ) : orgs.data.length === 0 ? (
        <EmptyState title={t('admin.noOrganizations')} />
      ) : (
        <ul className="divide-y divide-line rounded-panel border border-line">
          {orgs.data.map((org) => (
            <li key={org.id} className="flex items-center justify-between gap-3 px-3 py-2">
              {editing?.id === org.id ? (
                <form
                  className="flex flex-1 items-center gap-2"
                  onSubmit={(event) => {
                    event.preventDefault()
                    if (editing.name.trim().length >= 2)
                      rename.mutate(
                        { id: org.id, name: editing.name.trim() },
                        { onSuccess: () => setEditing(null) },
                      )
                  }}
                >
                  <Input
                    aria-label={t('admin.organizationName')}
                    autoFocus
                    value={editing.name}
                    onChange={(e) => setEditing({ id: org.id, name: e.target.value })}
                  />
                  <Button type="submit" size="icon" aria-label={t('common.save')}>
                    <Check aria-hidden className="size-4" />
                  </Button>
                  <Button
                    variant="ghost"
                    size="icon"
                    aria-label={t('common.cancel')}
                    onClick={() => setEditing(null)}
                  >
                    <X aria-hidden className="size-4" />
                  </Button>
                </form>
              ) : (
                <>
                  <span>
                    <span className="block font-medium">{org.name}</span>
                    <span className="text-xs text-dim">
                      {t('admin.people', { count: org.users, n: formatNumber(org.users) })}
                    </span>
                  </span>
                  <Button
                    variant="ghost"
                    size="icon"
                    aria-label={t('admin.rename', { name: org.name })}
                    onClick={() => setEditing({ id: org.id, name: org.name })}
                  >
                    <Pencil aria-hidden className="size-4" />
                  </Button>
                </>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
