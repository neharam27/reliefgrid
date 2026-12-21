/** The camp manager's screen: who is here, whether the camp is open, and what is in stock. */
import { useQueryClient } from '@tanstack/react-query'
import { Minus, PackagePlus, Plus, Trash2, TriangleAlert } from 'lucide-react'
import { useEffect, useId, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useTheme } from '@/app/theme'
import { EmptyState, ErrorState, Loading, OfflineBanner, useOnline } from '@/components/feedback'
import { LanguageToggle } from '@/components/LanguageToggle'
import { Button } from '@/components/ui/button'
import { Dialog } from '@/components/ui/dialog'
import { Input } from '@/components/ui/field'
import { signOut } from '@/features/auth/session'
import { useAuth } from '@/features/auth/store'
import { ApiError } from '@/lib/api/client'
import type { CampDetail } from '@/lib/api/types'
import { cn } from '@/lib/cn'
import { formatNumber } from '@/lib/format'
import { HoldButton } from './HoldButton'
import { campKeys, useCampChanges, useMyCamp } from './queries'
import { itemKey, supplyName, validItemKey } from './supplies'
import { useOccupancy } from './useOccupancy'

export function Component() {
  const { t } = useTranslation()
  useTheme('field')
  const user = useAuth((s) => s.user)
  const [busy, setBusy] = useState(false)
  const camp = useMyCamp(busy)

  return (
    <div className="mx-auto flex min-h-dvh max-w-xl flex-col">
      <header className="flex items-center justify-between gap-2 border-b border-line px-4 py-2">
        <p className="font-semibold">ReliefGrid</p>
        <div className="flex items-center gap-2">
          <LanguageToggle />
          <Button variant="ghost" size="sm" onClick={() => void signOut()}>
            {t('common.signOut')}
          </Button>
        </div>
      </header>
      <OfflineBanner message={t('camp.offline')} />
      <main className="flex-1 space-y-6 px-4 py-5">
        {camp.isPending ? (
          <Loading />
        ) : camp.isError ? (
          camp.error instanceof ApiError && camp.error.status === 404 ? (
            <EmptyState title={t('camp.noneTitle')}>
              {t('camp.noneBody', { name: user?.name ?? '' })}
            </EmptyState>
          ) : (
            <ErrorState message={camp.error.message} onRetry={() => void camp.refetch()} />
          )
        ) : (
          <CampBody key={camp.data.id} camp={camp.data} onBusy={setBusy} />
        )}
      </main>
    </div>
  )
}

function CampBody({ camp, onBusy }: { camp: CampDetail; onBusy: (busy: boolean) => void }) {
  const { t } = useTranslation()
  const { patch } = useCampChanges(camp.id)
  const occupancy = useOccupancy({
    occupancy: camp.occupancy,
    max: camp.max_occupancy,
    send: (delta) => patch.mutateAsync({ occupancy_delta: delta }),
  })
  const working = occupancy.busy || patch.isPending
  useEffect(() => onBusy(working), [working, onBusy])
  // Offline, nothing can be saved, so nothing is offered. A change already on its way when the
  // connection dropped is kept in memory only: warn before the page is closed on it.
  const online = useOnline()
  useEffect(() => {
    if (!working) return
    const warn = (event: BeforeUnloadEvent) => event.preventDefault()
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [working])

  const share = camp.capacity ? Math.round((occupancy.shown / camp.capacity) * 100) : 0
  const over = occupancy.shown > camp.capacity
  const free = Math.max(0, camp.capacity - occupancy.shown)
  const problem = occupancy.failed ?? (patch.isError ? patch.error : null)

  return (
    <>
      <section aria-labelledby="camp-name">
        <h1 id="camp-name" className="text-xl font-semibold">
          {camp.name}
        </h1>
        <p className="text-sm text-dim">{camp.area ?? camp.address}</p>
      </section>

      <section aria-labelledby="people-heading" className="rounded-panel border border-line p-4">
        <h2 id="people-heading" className="text-sm font-medium text-dim">
          {t('camp.peopleHere')}
        </h2>
        <div className="mt-2 flex items-center justify-between gap-3">
          <HoldButton
            label={t('camp.remove')}
            disabled={!online || occupancy.shown <= 0}
            onStep={() => occupancy.step(-1)}
          >
            <Minus aria-hidden className="size-10" />
          </HoldButton>
          <div className="text-center">
            <p
              className="num text-6xl leading-none font-semibold"
              role="status"
              aria-live="polite"
              data-testid="occupancy"
            >
              {formatNumber(occupancy.shown)}
            </p>
            <p className="num mt-1 text-sm text-dim">
              {t('camp.ofBeds', { count: camp.capacity, beds: formatNumber(camp.capacity) })}
            </p>
          </div>
          <HoldButton
            label={t('camp.add')}
            disabled={!online || occupancy.shown >= camp.max_occupancy}
            onStep={() => occupancy.step(1)}
          >
            <Plus aria-hidden className="size-10" />
          </HoldButton>
        </div>
        <span
          role="meter"
          aria-label={t('camp.occupancyMeter')}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={Math.min(100, share)}
          aria-valuetext={t('camp.meterText', { share })}
          className="mt-4 block h-3 overflow-hidden rounded-full bg-line"
        >
          <span
            className={cn('block h-full rounded-full', over ? 'bg-critical' : 'bg-accent')}
            style={{ width: `${Math.min(100, share)}%` }}
          />
        </span>
        <p className="num mt-2 text-sm">
          {over
            ? t('camp.overCapacity', { over: formatNumber(occupancy.shown - camp.capacity) })
            : t('camp.free', { count: free, free: formatNumber(free) })}
        </p>
        {over && (
          <p className="mt-2 flex items-start gap-2 rounded-control border border-critical/60 bg-critical/10 px-3 py-2 text-sm">
            <TriangleAlert aria-hidden className="mt-0.5 size-4 shrink-0 text-danger-ink" />
            {t('camp.overWarning', { max: formatNumber(camp.max_occupancy) })}
          </p>
        )}
        {occupancy.shown >= camp.max_occupancy && (
          <p className="mt-2 text-sm text-dim">
            {t('camp.limit', { max: formatNumber(camp.max_occupancy) })}
          </p>
        )}
        {problem && (
          <p role="alert" className="mt-2 text-sm text-danger-ink">
            {problem.message}
          </p>
        )}
      </section>

      <OpenSwitch camp={camp} />
      <Beds camp={camp} />
      <Stock camp={camp} />
    </>
  )
}

function OpenSwitch({ camp }: { camp: CampDetail }) {
  const { t } = useTranslation()
  const { patch } = useCampChanges(camp.id)
  const online = useOnline()
  const label = useId()
  return (
    <section className="flex items-center justify-between gap-3 rounded-panel border border-line p-4">
      <div>
        <p id={label} className="font-medium">
          {camp.is_open ? t('camp.isOpen') : t('camp.isClosed')}
        </p>
        <p className="text-sm text-dim">{t('camp.openHint')}</p>
      </div>
      <button
        type="button"
        role="switch"
        aria-checked={camp.is_open}
        aria-labelledby={label}
        disabled={!online || patch.isPending}
        onClick={() => patch.mutate({ is_open: !camp.is_open })}
        className={cn(
          'relative h-9 w-16 shrink-0 rounded-full border-2 transition-colors disabled:opacity-60',
          camp.is_open ? 'border-accent bg-accent' : 'border-line bg-elev',
        )}
      >
        <span
          aria-hidden
          className={cn(
            'absolute top-0.5 size-7 rounded-full bg-white shadow transition-all',
            camp.is_open ? 'left-8' : 'left-0.5 border border-line',
          )}
        />
      </button>
      {patch.isError && (
        <p role="alert" className="basis-full text-sm text-danger-ink">
          {patch.error.message}
        </p>
      )}
    </section>
  )
}

function Beds({ camp }: { camp: CampDetail }) {
  const { t } = useTranslation()
  const { patch } = useCampChanges(camp.id)
  const online = useOnline()
  const [value, setValue] = useState(String(camp.capacity))
  const id = useId()
  const next = Number(value)
  const valid = Number.isInteger(next) && next >= 1 && next <= 100_000
  return (
    <section className="rounded-panel border border-line p-4">
      <label htmlFor={id} className="text-sm font-medium">
        {t('camp.beds')}
      </label>
      <div className="mt-2 flex gap-2">
        <Input
          id={id}
          inputMode="numeric"
          value={value}
          onChange={(event) => setValue(event.target.value.replace(/\D/g, ''))}
          aria-invalid={!valid}
          className="num max-w-32"
        />
        <Button
          variant="outline"
          disabled={!online || !valid || next === camp.capacity || patch.isPending}
          onClick={() => patch.mutate({ capacity: next })}
        >
          {t('common.save')}
        </Button>
      </div>
      {patch.isError && (
        <p role="alert" className="mt-2 text-sm text-danger-ink">
          {patch.error.message}
        </p>
      )}
    </section>
  )
}

interface Row {
  item: string
  quantity: string
  threshold: string
  isNew: boolean
}

const toRows = (camp: CampDetail): Row[] =>
  camp.inventory.map((i) => ({
    item: i.item,
    quantity: String(i.quantity),
    threshold: String(i.low_threshold),
    isNew: false,
  }))

function Stock({ camp }: { camp: CampDetail }) {
  const { t } = useTranslation()
  const client = useQueryClient()
  const { stock, remove } = useCampChanges(camp.id)
  const online = useOnline()
  const [rows, setRows] = useState<Row[]>(() => toRows(camp))
  const [fresh, setFresh] = useState({ item: '', quantity: '', threshold: '' })
  const [refused, setRefused] = useState<'itemNameInvalid' | 'itemExists' | null>(null)
  const [removing, setRemoving] = useState<string | null>(null)
  const nameInput = useRef<HTMLInputElement>(null)
  const drop = (item: string) => setRows((all) => all.filter((r) => r.item !== item))
  const closeRemove = () => {
    remove.reset()
    setRemoving(null)
  }

  const saved = new Map(camp.inventory.map((i) => [i.item, i]))
  const changed = rows.filter((row) => {
    const before = saved.get(row.item)
    return (
      row.isNew ||
      before?.quantity !== Number(row.quantity) ||
      before?.low_threshold !== Number(row.threshold)
    )
  })
  const valid = changed.every(
    (row) => row.quantity !== '' && row.threshold !== '' && Number.isFinite(Number(row.quantity)),
  )
  const set = (item: string, field: 'quantity' | 'threshold', value: string) =>
    setRows((all) =>
      all.map((r) => (r.item === item ? { ...r, [field]: value.replace(/\D/g, '') } : r)),
    )

  const save = () =>
    stock.mutate(
      {
        items: changed.map((r) => ({
          item: r.item,
          quantity: Number(r.quantity),
          low_threshold: Number(r.threshold),
        })),
      },
      {
        onSuccess: (updated) => {
          setRows(toRows(updated))
          void client.invalidateQueries({ queryKey: campKeys.mine })
        },
      },
    )

  const addItem = () => {
    const key = itemKey(fresh.item)
    if (!key) return
    if (!validItemKey(key)) return setRefused('itemNameInvalid')
    if (rows.some((r) => r.item === key)) return setRefused('itemExists')
    setRefused(null)
    setRows((all) => [
      ...all,
      {
        item: key,
        quantity: fresh.quantity || '0',
        threshold: fresh.threshold || '0',
        isNew: true,
      },
    ])
    setFresh({ item: '', quantity: '', threshold: '' })
  }

  return (
    <section
      aria-labelledby="stock-heading"
      className="space-y-3 rounded-panel border border-line p-4"
    >
      <h2 id="stock-heading" className="font-medium">
        {t('camp.stock')}
      </h2>
      <ul className="space-y-3">
        {rows.map((row) => {
          const low = Number(row.quantity) <= Number(row.threshold)
          return (
            <li
              key={row.item}
              data-testid={`stock-${row.item}`}
              data-low={low}
              className={cn(
                'rounded-control border p-3',
                low ? 'border-high bg-high/10' : 'border-line',
              )}
            >
              <div className="flex items-center gap-2 font-medium">
                <p className="min-w-0 flex-1 break-words">{supplyName(row.item)}</p>
                {low && (
                  <span className="inline-flex items-center gap-1 text-sm text-high-ink">
                    <TriangleAlert aria-hidden className="size-4" />
                    {t('camp.low')}
                  </span>
                )}
                <Button
                  variant="ghost"
                  size="icon"
                  aria-label={t('camp.removeItem', { name: supplyName(row.item) })}
                  disabled={!row.isNew && !online}
                  // A row not yet saved is only on this phone, so it just goes.
                  onClick={() => (row.isNew ? drop(row.item) : setRemoving(row.item))}
                >
                  <Trash2 aria-hidden className="size-4" />
                </Button>
              </div>
              <div className="mt-2 grid grid-cols-2 gap-3">
                <label className="text-xs text-dim">
                  {t('camp.inStock')}
                  <Input
                    inputMode="numeric"
                    value={row.quantity}
                    onChange={(e) => set(row.item, 'quantity', e.target.value)}
                    className="num mt-1 h-12 text-base text-ink"
                  />
                </label>
                <label className="text-xs text-dim">
                  {t('camp.alertAt')}
                  <Input
                    inputMode="numeric"
                    value={row.threshold}
                    onChange={(e) => set(row.item, 'threshold', e.target.value)}
                    className="num mt-1 h-12 text-base text-ink"
                  />
                </label>
              </div>
            </li>
          )
        })}
      </ul>

      <div className="space-y-2 border-t border-line pt-3">
        <p className="text-sm font-medium">{t('camp.addItem')}</p>
        <div className="grid grid-cols-[1fr_5rem_5rem] gap-2">
          <Input
            ref={nameInput}
            aria-label={t('camp.itemName')}
            aria-invalid={refused !== null}
            placeholder={t('camp.itemPlaceholder')}
            value={fresh.item}
            onChange={(e) => {
              setRefused(null)
              setFresh({ ...fresh, item: e.target.value })
            }}
          />
          <Input
            aria-label={t('camp.inStock')}
            inputMode="numeric"
            placeholder="0"
            value={fresh.quantity}
            onChange={(e) => setFresh({ ...fresh, quantity: e.target.value.replace(/\D/g, '') })}
          />
          <Input
            aria-label={t('camp.alertAt')}
            inputMode="numeric"
            placeholder="0"
            value={fresh.threshold}
            onChange={(e) => setFresh({ ...fresh, threshold: e.target.value.replace(/\D/g, '') })}
          />
        </div>
        <Button variant="outline" size="sm" onClick={addItem} disabled={!fresh.item.trim()}>
          <PackagePlus aria-hidden className="size-4" />
          {t('common.add')}
        </Button>
        {refused && (
          <p role="alert" className="text-sm text-danger-ink">
            {t(`camp.${refused}`)}
          </p>
        )}
      </div>

      {stock.isError && (
        <p role="alert" className="text-sm text-danger-ink">
          {stock.error.message}
        </p>
      )}
      <Button
        size="lg"
        className="w-full"
        disabled={!online || changed.length === 0 || !valid || stock.isPending}
        onClick={save}
      >
        {stock.isPending ? t('camp.saving') : t('camp.saveStock', { count: changed.length })}
      </Button>

      <Dialog
        open={removing !== null}
        onClose={closeRemove}
        title={t('camp.removeTitle', { name: supplyName(removing ?? '') })}
        fallbackFocus={nameInput}
      >
        <p className="text-sm">{t('camp.removeBody')}</p>
        {remove.isError && (
          <p role="alert" className="mt-2 text-sm text-danger-ink">
            {remove.error.message}
          </p>
        )}
        <div className="mt-4 flex justify-end gap-2">
          <Button variant="ghost" onClick={closeRemove}>
            {t('common.cancel')}
          </Button>
          <Button
            disabled={!online || remove.isPending}
            onClick={() => {
              if (removing === null) return
              remove.mutate(removing, {
                onSuccess: () => {
                  drop(removing)
                  closeRemove()
                },
              })
            }}
          >
            {t('camp.removeConfirm')}
          </Button>
        </div>
      </Dialog>
    </section>
  )
}
