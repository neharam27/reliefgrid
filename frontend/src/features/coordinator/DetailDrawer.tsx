import { zodResolver } from '@hookform/resolvers/zod'
import { motion, useReducedMotion } from 'framer-motion'
import { ArrowLeft, Check, Pencil, X } from 'lucide-react'
import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { z } from 'zod'
import { ErrorState, Loading, TimeAgo } from '@/components/feedback'
import { PinPicker } from '@/components/map/PinPicker'
import { ConfidenceBar } from '@/components/metrics'
import { NeedIcons, StatusPill, UrgencyBadge, VulnerableChips } from '@/components/urgency'
import { Button } from '@/components/ui/button'
import { Dialog } from '@/components/ui/dialog'
import { Field, Input, Select, Textarea } from '@/components/ui/field'
import { ApiError } from '@/lib/api/client'
import type { HistoryEntry, RequestDetail, RequestPatch } from '@/lib/api/types'
import { NEEDS, URGENCY, VULNERABLE, WATER_LEVEL } from '@/lib/domain'
import { formatDistance, titleCase } from '@/lib/format'
import { useDecision, useRequestDetail } from './queries'
import { useReviewActions } from './ReviewTab'
import { useDashboard } from './state'
import { notify } from './toast'
import { useQuery } from '@tanstack/react-query'
import { api, unwrap } from '@/lib/api/client'

type EditableKey =
  | 'urgency'
  | 'need_types'
  | 'vulnerable'
  | 'people_count'
  | 'water_level'
  | 'description'
  | 'summary_en'
  | 'location_text'
  | 'area'
  | 'contact_phone'
  | 'location'

const LABEL: Record<EditableKey, string> = {
  urgency: 'Urgency',
  need_types: 'Needs',
  vulnerable: 'Vulnerable people',
  people_count: 'People',
  water_level: 'Water level',
  description: 'Description',
  summary_en: 'Summary',
  location_text: 'Place described',
  area: 'Area',
  contact_phone: 'Phone',
  location: 'Map position',
}

const show = (value: unknown): string =>
  value == null || value === ''
    ? 'none'
    : Array.isArray(value)
      ? value.join(', ') || 'none'
      : String(value)

const schema = z.object({
  urgency: z.enum(['critical', 'high', 'medium', 'low']),
  need_types: z.array(z.string()),
  vulnerable: z.array(z.string()),
  people_count: z.string().regex(/^\d{0,4}$/, 'Enter a whole number'),
  water_level: z.string(),
  description: z.string().max(4000),
  location_text: z.string().max(300),
  area: z.string().max(100),
  contact_phone: z.string().max(20),
})
type FormValues = z.infer<typeof schema>

const initial = (r: RequestDetail): FormValues => ({
  urgency: r.urgency,
  need_types: r.need_types,
  vulnerable: r.vulnerable,
  people_count: r.people_count?.toString() ?? '',
  water_level: r.water_level ?? '',
  description: r.description ?? '',
  location_text: r.location_text ?? '',
  area: r.area ?? '',
  contact_phone: r.contact_phone ?? '',
})

/** Only what the person changed, so an edit never overwrites someone else's work. */
export function buildPatch(
  request: RequestDetail,
  values: FormValues,
  pin: { lat: number; lng: number } | null,
): Partial<RequestPatch> {
  const before = initial(request)
  const patch: Record<string, unknown> = {}
  for (const key of Object.keys(values) as (keyof FormValues)[]) {
    if (JSON.stringify(values[key]) === JSON.stringify(before[key])) continue
    if (key === 'people_count') patch[key] = values[key] === '' ? null : Number(values[key])
    else if (key === 'water_level') patch[key] = values[key] || null
    else patch[key] = values[key]
  }
  if (pin && (pin.lat !== request.lat || pin.lng !== request.lng)) {
    patch['lat'] = pin.lat
    patch['lng'] = pin.lng
  }
  return patch as Partial<RequestPatch>
}

function changesOf(request: RequestDetail, patch: Partial<RequestPatch>) {
  return Object.keys(patch)
    .flatMap((key) => {
      if (key === 'version') return []
      if (key === 'lat' || key === 'lng')
        return key === 'lat' ? [['location', 'moved'] as const] : []
      return [[key, patch[key as keyof RequestPatch]] as const]
    })
    .map(([key, mine]) => ({
      key: key as EditableKey,
      mine,
      theirs:
        key === 'location'
          ? request.lat != null
            ? `${request.lat.toFixed(5)}, ${request.lng?.toFixed(5)}`
            : 'none'
          : request[key as keyof RequestDetail],
    }))
}

function EditForm({ request, onDone }: { request: RequestDetail; onDone: () => void }) {
  const decide = useDecision()
  const [pin, setPin] = useState(
    request.lat != null && request.lng != null ? { lat: request.lat, lng: request.lng } : null,
  )
  const [conflict, setConflict] = useState<{
    patch: Partial<RequestPatch>
    latest: RequestDetail
  } | null>(null)
  const form = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: initial(request),
  })
  const { errors } = form.formState

  const save = (patch: Partial<RequestPatch>, version: number) =>
    decide.mutate(
      { kind: 'edit', id: request.id, patch: { ...patch, version } as RequestPatch },
      {
        onSuccess: () => {
          notify('Saved.')
          onDone()
        },
        onError: async (error) => {
          if (error instanceof ApiError && error.slug === 'version-conflict') {
            const latest = await unwrap(
              api.GET('/api/v1/requests/{request_id}', {
                params: { path: { request_id: request.id } },
              }),
            )
            setConflict({ patch, latest })
          } else notify(error.message, 'error')
        },
      },
    )

  const submit = form.handleSubmit((values) => {
    const patch = buildPatch(request, values, pin)
    if (Object.keys(patch).length === 0) return onDone()
    save(patch, request.version)
  })

  const toggle = (name: 'need_types' | 'vulnerable', option: string) => {
    const current = form.getValues(name)
    form.setValue(
      name,
      current.includes(option) ? current.filter((o) => o !== option) : [...current, option],
      { shouldDirty: true },
    )
  }

  return (
    <form onSubmit={submit} className="space-y-3" noValidate>
      <Field label="Urgency">
        {(a) => (
          <Select {...a} {...form.register('urgency')}>
            {Object.entries(URGENCY).map(([v, { label }]) => (
              <option key={v} value={v}>
                {label}
              </option>
            ))}
          </Select>
        )}
      </Field>
      <fieldset className="space-y-1">
        <legend className="text-sm font-medium">Needs</legend>
        <div className="flex flex-wrap gap-x-4 gap-y-1">
          {Object.entries(NEEDS).map(([value, { label }]) => (
            <label key={value} className="flex items-center gap-1.5 text-sm">
              <input
                type="checkbox"
                className="size-4"
                checked={form.watch('need_types').includes(value)}
                onChange={() => toggle('need_types', value)}
              />
              {label}
            </label>
          ))}
        </div>
      </fieldset>
      <fieldset className="space-y-1">
        <legend className="text-sm font-medium">Vulnerable people</legend>
        <div className="flex flex-wrap gap-x-4 gap-y-1">
          {Object.entries(VULNERABLE).map(([value, label]) => (
            <label key={value} className="flex items-center gap-1.5 text-sm">
              <input
                type="checkbox"
                className="size-4"
                checked={form.watch('vulnerable').includes(value)}
                onChange={() => toggle('vulnerable', value)}
              />
              {label}
            </label>
          ))}
        </div>
      </fieldset>
      <div className="grid grid-cols-2 gap-3">
        <Field label="People" error={errors.people_count?.message}>
          {(a) => <Input {...a} inputMode="numeric" {...form.register('people_count')} />}
        </Field>
        <Field label="Water level">
          {(a) => (
            <Select {...a} {...form.register('water_level')}>
              <option value="">Not known</option>
              {Object.entries(WATER_LEVEL).map(([v, l]) => (
                <option key={v} value={v}>
                  {l}
                </option>
              ))}
            </Select>
          )}
        </Field>
      </div>
      <Field label="Description">
        {(a) => <Textarea {...a} {...form.register('description')} />}
      </Field>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Place described">
          {(a) => <Input {...a} {...form.register('location_text')} />}
        </Field>
        <Field label="Area">{(a) => <Input {...a} {...form.register('area')} />}</Field>
      </div>
      <Field label="Phone">
        {(a) => <Input {...a} inputMode="tel" {...form.register('contact_phone')} />}
      </Field>
      <div className="space-y-1">
        <p className="text-sm font-medium">Position on the map</p>
        <PinPicker value={pin} onChange={setPin} height={200} />
      </div>
      <div className="flex gap-2 pt-1">
        <Button type="submit" disabled={decide.isPending}>
          {decide.isPending ? 'Saving…' : 'Save changes'}
        </Button>
        <Button variant="outline" onClick={onDone}>
          Cancel
        </Button>
      </div>

      <Dialog
        open={conflict !== null}
        onClose={() => setConflict(null)}
        title="Someone else changed this request"
      >
        {conflict && (
          <div className="space-y-3 text-sm">
            <p>
              It was updated while you were editing. Here is what you changed, next to what it says
              now.
            </p>
            <table className="w-full text-left">
              <thead>
                <tr className="text-xs text-dim">
                  <th className="pb-1">Field</th>
                  <th>Yours</th>
                  <th>Now</th>
                </tr>
              </thead>
              <tbody>
                {changesOf(conflict.latest, conflict.patch).map((c) => (
                  <tr key={c.key} className="border-t border-line align-top">
                    <td className="py-1 pr-2 font-medium">{LABEL[c.key]}</td>
                    <td className="pr-2">{show(c.mine)}</td>
                    <td>{show(c.theirs)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="flex gap-2">
              <Button
                onClick={() => {
                  save(conflict.patch, conflict.latest.version)
                  setConflict(null)
                }}
              >
                Keep my changes
              </Button>
              <Button
                variant="outline"
                onClick={() => {
                  setConflict(null)
                  onDone()
                }}
              >
                Use what is there now
              </Button>
            </div>
          </div>
        )}
      </Dialog>
    </form>
  )
}

const ACTION_LABEL: Record<string, string> = {
  created: 'Reported',
  approved: 'Approved',
  rejected: 'Rejected',
  claimed: 'Claimed',
  released: 'Released',
  assigned: 'Assigned',
  edited: 'Edited',
}

function History({ entries }: { entries: HistoryEntry[] }) {
  if (entries.length === 0) return null
  return (
    <section aria-label="History">
      <h3 className="mb-1 text-xs font-medium text-dim">History</h3>
      <ol className="space-y-1.5 border-l border-line pl-3">
        {entries.map((entry, i) => {
          const from = entry.before?.['status'] as string | undefined
          const to = entry.after?.['status'] as string | undefined
          return (
            <li key={i} className="text-xs">
              <span className="font-medium">
                {ACTION_LABEL[entry.action] ?? titleCase(entry.action)}
              </span>
              {from && to && from !== to && (
                <span className="text-dim">
                  {' '}
                  · {titleCase(from)} → {titleCase(to)}
                </span>
              )}
              <span className="text-dim"> · {entry.actor_name ?? 'System'} · </span>
              <TimeAgo value={entry.created_at} className="text-dim" />
            </li>
          )
        })}
      </ol>
    </section>
  )
}

function Assign({ request }: { request: RequestDetail }) {
  const decide = useDecision()
  const near = useQuery({
    queryKey: ['volunteers', 'near', request.lat, request.lng],
    queryFn: () =>
      unwrap(
        api.GET('/api/v1/volunteers/active', {
          params: {
            query:
              request.lat != null && request.lng != null
                ? { lat: request.lat, lng: request.lng }
                : {},
          },
        }),
      ),
  })
  return (
    <Field label="Send a volunteer" hint="Nearest first">
      {(a) => (
        <Select
          {...a}
          value=""
          disabled={decide.isPending || near.isPending}
          onChange={(e) => {
            if (!e.target.value) return
            decide.mutate(
              {
                kind: 'assign',
                id: request.id,
                version: request.version,
                volunteerId: e.target.value,
              },
              {
                onSuccess: () => notify('Volunteer assigned.'),
                onError: (err) => notify(err.message, 'error'),
              },
            )
          }}
        >
          <option value="">{near.isPending ? 'Loading volunteers…' : 'Choose a volunteer'}</option>
          {near.data?.map((v) => (
            <option key={v.id} value={v.id}>
              {v.name}
              {v.distance_m != null ? ` · ${formatDistance(v.distance_m)}` : ''} · {v.active_tasks}{' '}
              task{v.active_tasks === 1 ? '' : 's'}
            </option>
          ))}
        </Select>
      )}
    </Field>
  )
}

/** Everything about one request, with the actions a coordinator can take on it. */
export function DetailDrawer({ onAdvance }: { onAdvance: (id: string) => void }) {
  const { selectedId, select, editing, setEditing } = useDashboard()
  const detail = useRequestDetail(selectedId)
  const act = useReviewActions()
  const still = useReducedMotion()
  const request = detail.data

  const close = () => {
    setEditing(false)
    select(null)
  }
  const finish = (kind: 'approve' | 'reject') => {
    if (!request) return
    act(request, kind)
    onAdvance(request.id)
  }
  const holder = request?.claimed_by_name

  return (
    <motion.aside
      aria-label="Request details"
      data-testid="detail-drawer"
      initial={still ? false : { x: '100%' }}
      animate={{ x: 0 }}
      transition={{ duration: 0.2, ease: 'easeOut' }}
      className="absolute inset-0 z-20 flex flex-col bg-elev"
    >
      <div className="flex items-center gap-2 border-b border-line px-3 py-2">
        <Button variant="ghost" size="icon" onClick={close} aria-label="Close details">
          <ArrowLeft aria-hidden className="size-4" />
        </Button>
        <h2 className="flex-1 font-semibold">{request?.area ?? 'Request'}</h2>
        {request && !editing && (
          <Button variant="outline" size="sm" onClick={() => setEditing(true)}>
            <Pencil aria-hidden className="size-3.5" />
            Edit
          </Button>
        )}
      </div>

      <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-3">
        {detail.isPending && <Loading />}
        {detail.isError && (
          <ErrorState message={detail.error.message} onRetry={() => void detail.refetch()} />
        )}
        {request && editing && (
          <EditForm key={request.version} request={request} onDone={() => setEditing(false)} />
        )}
        {request && !editing && (
          <>
            <div className="flex flex-wrap items-center gap-2">
              <UrgencyBadge urgency={request.urgency} />
              <StatusPill status={request.status} />
              <NeedIcons needs={request.need_types} labelled />
              <VulnerableChips groups={request.vulnerable} />
            </div>
            {request.urgency_reasons.length > 0 && (
              <ul className="flex flex-wrap gap-1.5" aria-label="Why this urgency">
                {request.urgency_reasons.map((reason) => (
                  <li key={reason} className="rounded-full border border-line px-2 py-0.5 text-xs">
                    {reason}
                  </li>
                ))}
              </ul>
            )}
            <p className="text-sm whitespace-pre-wrap">{request.description}</p>
            <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-sm">
              <dt className="text-dim">Place</dt>
              <dd>
                {request.location_text ?? 'not given'}
                {request.lat == null && ' (not on the map)'}
              </dd>
              <dt className="text-dim">People</dt>
              <dd>{request.people_count ?? 'not given'}</dd>
              <dt className="text-dim">Water</dt>
              <dd>{request.water_level ? WATER_LEVEL[request.water_level] : 'not given'}</dd>
              <dt className="text-dim">Phone</dt>
              <dd className="num">{request.contact_phone ?? 'not given'}</dd>
              <dt className="text-dim">Reported</dt>
              <dd>
                <TimeAgo value={request.created_at} />
              </dd>
              {holder && (
                <>
                  <dt className="text-dim">Volunteer</dt>
                  <dd>{holder}</dd>
                </>
              )}
            </dl>
            <div className="space-y-2">
              <ConfidenceBar label="Understanding of the message" value={request.ai_confidence} />
              <ConfidenceBar label="Location" value={request.geocode_confidence} />
            </div>
            {request.review_reasons.length > 0 && (
              <p className="text-sm">Held for review: {request.review_reasons.join(', ')}</p>
            )}

            {request.status === 'needs_review' && (
              <div className="flex gap-2">
                <Button onClick={() => finish('approve')}>
                  <Check aria-hidden className="size-4" />
                  Approve
                </Button>
                <Button variant="danger" onClick={() => finish('reject')}>
                  <X aria-hidden className="size-4" />
                  Reject
                </Button>
              </div>
            )}
            {['open', 'claimed', 'en_route'].includes(request.status) && (
              <Assign request={request} />
            )}
            {(request.cluster?.length ?? 0) > 1 && (
              <section aria-label="Related reports">
                <h3 className="mb-1 text-xs font-medium text-dim">Related reports</h3>
                <ul className="space-y-1 text-xs">
                  {request.cluster?.map((m) => (
                    <li key={m.id}>
                      {m.summary_en ?? m.area} · <TimeAgo value={m.created_at} />
                    </li>
                  ))}
                </ul>
              </section>
            )}
            <History entries={request.history ?? []} />
          </>
        )}
      </div>
    </motion.aside>
  )
}
