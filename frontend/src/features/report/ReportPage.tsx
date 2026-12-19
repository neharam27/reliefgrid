import { zodResolver } from '@hookform/resolvers/zod'
import { useMutation, useQuery } from '@tanstack/react-query'
import { Check, ChevronLeft } from 'lucide-react'
import { QRCodeSVG } from 'qrcode.react'
import { useEffect, useState } from 'react'
import { useForm } from 'react-hook-form'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'
import { z } from 'zod'
import { useTheme } from '@/app/theme'
import { LanguageToggle } from '@/components/LanguageToggle'
import { PinPicker, type Pin } from '@/components/map/PinPicker'
import { Button } from '@/components/ui/button'
import { Field, Input, Select, Textarea } from '@/components/ui/field'
import { api, ApiError, unwrap } from '@/lib/api/client'
import type { FormSubmission } from '@/lib/api/types'
import { NEEDS, VULNERABLE, WATER_LEVEL } from '@/lib/domain'

export const reportSchema = z.object({
  description: z.string().trim().min(3, 'report.errors.description').max(4000),
  need_types: z.array(z.string()),
  people_count: z.string().regex(/^\d{0,4}$/, 'report.errors.people'),
  vulnerable: z.array(z.string()),
  water_level: z.string(),
  location_text: z.string().max(300),
  name: z.string().max(100),
  phone: z
    .string()
    .trim()
    .regex(/^\+?[\d\s()-]{10,18}$/, 'report.errors.phone'),
})
export type ReportValues = z.infer<typeof reportSchema>

const STEPS: { title: string; fields: (keyof ReportValues)[] }[] = [
  {
    title: 'report.steps.what',
    fields: ['description', 'need_types', 'people_count', 'vulnerable', 'water_level'],
  },
  { title: 'report.steps.where', fields: ['location_text'] },
  { title: 'report.steps.contact', fields: ['name', 'phone'] },
]

/** What the API wants: empty answers left out, numbers as numbers. */
export function toSubmission(values: ReportValues, pin: Pin | null): FormSubmission {
  const body: Record<string, unknown> = {
    description: values.description.trim(),
    phone: values.phone.trim(),
    need_types: values.need_types,
    vulnerable: values.vulnerable,
  }
  if (values.people_count) body['people_count'] = Number(values.people_count)
  if (values.water_level) body['water_level'] = values.water_level
  if (values.location_text.trim()) body['location_text'] = values.location_text.trim()
  if (values.name.trim()) body['name'] = values.name.trim()
  if (pin) Object.assign(body, { lat: pin.lat, lng: pin.lng })
  return body as unknown as FormSubmission
}

function Choices({
  legend,
  options,
  value,
  onChange,
}: {
  legend: string
  options: Record<string, string>
  value: string[]
  onChange: (next: string[]) => void
}) {
  return (
    <fieldset>
      <legend className="mb-1 text-sm font-medium">{legend}</legend>
      <div className="flex flex-wrap gap-2">
        {Object.entries(options).map(([key, label]) => {
          const on = value.includes(key)
          return (
            <label
              key={key}
              className={`flex min-h-12 cursor-pointer items-center gap-2 rounded-control border px-4 text-sm ${on ? 'border-accent bg-accent/10 font-medium' : 'border-line'}`}
            >
              <input
                type="checkbox"
                className="sr-only"
                checked={on}
                onChange={() => onChange(on ? value.filter((v) => v !== key) : [...value, key])}
              />
              {on && <Check aria-hidden className="size-4" />}
              {label}
            </label>
          )
        })}
      </div>
    </fieldset>
  )
}

function Done({ code, id }: { code: string; id: string }) {
  const { t } = useTranslation()
  const link = `${window.location.origin}/track/${id}`
  return (
    <main className="mx-auto max-w-md px-4 py-10 text-center" data-testid="report-done">
      <h1 className="text-2xl font-semibold">{t('report.done.title')}</h1>
      <p className="mt-2 text-dim">{t('report.done.keep')}</p>
      <p
        className="num my-6 rounded-panel border border-line bg-elev py-4 text-3xl font-semibold tracking-wider"
        data-testid="tracking-code"
      >
        {code}
      </p>
      <div className="mx-auto w-fit rounded-control bg-white p-3">
        <QRCodeSVG value={link} size={160} title={t('report.done.qr')} />
      </div>
      <Button asChild size="lg" className="mt-6 w-full">
        <Link to={`/track/${id}`}>{t('report.done.see')}</Link>
      </Button>
      <p className="mt-4 text-sm text-dim">{t('report.done.emergency')}</p>
    </main>
  )
}

export function Component() {
  const { t } = useTranslation()
  useTheme('field')
  const [step, setStep] = useState(0)
  const [pin, setPin] = useState<Pin | null>(null)
  const form = useForm<ReportValues>({
    resolver: zodResolver(reportSchema),
    defaultValues: {
      description: '',
      need_types: [],
      people_count: '',
      vulnerable: [],
      water_level: '',
      location_text: '',
      name: '',
      phone: '',
    },
  })
  const { errors } = form.formState
  const place = form.watch('location_text')

  const [suggest, setSuggest] = useState('')
  useEffect(() => {
    const timer = setTimeout(() => setSuggest(place.trim()), 250)
    return () => clearTimeout(timer)
  }, [place])
  const places = useQuery({
    queryKey: ['places', suggest],
    queryFn: () => unwrap(api.GET('/api/v1/public/places', { params: { query: { q: suggest } } })),
    enabled: suggest.length >= 2,
    staleTime: Infinity,
  })

  const send = useMutation({
    mutationFn: (values: ReportValues) =>
      unwrap(api.POST('/api/v1/intake/form', { body: toSubmission(values, pin) })),
  })

  if (send.data) return <Done code={send.data.tracking_code} id={send.data.tracking_id} />

  const next = async () => {
    if (await form.trigger(STEPS[step]?.fields)) setStep((s) => s + 1)
  }
  const choosePlace = (value: string) => {
    form.setValue('location_text', value)
    const match = places.data?.find((p) => p.name === value)
    if (match) setPin({ lat: match.lat, lng: match.lng })
  }
  const last = step === STEPS.length - 1
  const failure = send.error instanceof ApiError ? send.error : null

  return (
    <main className="mx-auto max-w-md px-4 py-6">
      <header className="mb-4 flex items-center gap-2">
        {step > 0 ? (
          <Button
            variant="ghost"
            size="icon"
            onClick={() => setStep(step - 1)}
            aria-label={t('common.back')}
          >
            <ChevronLeft aria-hidden className="size-5" />
          </Button>
        ) : (
          <Link to="/" className="text-sm text-accent">
            ← ReliefGrid
          </Link>
        )}
        <LanguageToggle className="ml-auto" />
        <p className="num text-sm text-dim">
          {t('report.step', { n: step + 1, total: STEPS.length })}
        </p>
      </header>
      <h1 className="mb-4 text-2xl font-semibold">{t(STEPS[step]?.title ?? '')}</h1>

      <form
        onSubmit={(e) => {
          e.preventDefault()
          if (last) void form.handleSubmit((v) => send.mutate(v))()
          else void next()
        }}
        className="space-y-5"
        noValidate
      >
        {step === 0 && (
          <>
            <Field
              label={t('report.describe')}
              error={errors.description?.message && t(errors.description.message)}
            >
              {(a) => (
                <Textarea
                  {...a}
                  placeholder={t('report.describePlaceholder')}
                  {...form.register('description')}
                />
              )}
            </Field>
            <Choices
              legend={t('report.needs')}
              options={Object.fromEntries(Object.entries(NEEDS).map(([k, v]) => [k, v.label]))}
              value={form.watch('need_types')}
              onChange={(v) => form.setValue('need_types', v)}
            />
            <Field
              label={t('report.people')}
              error={errors.people_count?.message && t(errors.people_count.message)}
            >
              {(a) => (
                <Input
                  {...a}
                  inputMode="numeric"
                  className="h-12"
                  {...form.register('people_count')}
                />
              )}
            </Field>
            <Choices
              legend={t('report.vulnerable')}
              options={VULNERABLE}
              value={form.watch('vulnerable')}
              onChange={(v) => form.setValue('vulnerable', v)}
            />
            <Field label={t('report.water')}>
              {(a) => (
                <Select {...a} className="h-12" {...form.register('water_level')}>
                  <option value="">{t('report.notSure')}</option>
                  {Object.entries(WATER_LEVEL).map(([v, l]) => (
                    <option key={v} value={v}>
                      {l}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
          </>
        )}
        {step === 1 && (
          <>
            <Field label={t('report.street')} hint={t('report.streetHint')}>
              {(a) => (
                <>
                  <Input
                    {...a}
                    list="places"
                    className="h-12"
                    autoComplete="off"
                    {...form.register('location_text', {
                      onChange: (e) => choosePlace(e.target.value),
                    })}
                  />
                  <datalist id="places">
                    {places.data?.map((p) => (
                      <option key={p.name} value={p.name} />
                    ))}
                  </datalist>
                </>
              )}
            </Field>
            <div>
              <p className="mb-1 text-sm font-medium">{t('report.pinTitle')}</p>
              <PinPicker value={pin} onChange={setPin} />
              <p className="mt-1 text-xs text-dim">
                {pin ? t('report.pinDrag') : t('report.pinTap')}
              </p>
            </div>
          </>
        )}
        {step === 2 && (
          <>
            <Field label={t('report.name')}>
              {(a) => (
                <Input {...a} autoComplete="name" className="h-12" {...form.register('name')} />
              )}
            </Field>
            <Field
              label={t('report.phone')}
              error={errors.phone?.message && t(errors.phone.message)}
              hint={t('report.phoneHint')}
            >
              {(a) => (
                <Input
                  {...a}
                  type="tel"
                  inputMode="tel"
                  autoComplete="tel"
                  className="h-12"
                  {...form.register('phone')}
                />
              )}
            </Field>
            {failure && (
              <p role="alert" className="text-sm text-danger-ink">
                {failure.status === 429 ? t('report.tooMany') : failure.message}
              </p>
            )}
          </>
        )}
        <Button type="submit" size="lg" className="h-14 w-full" disabled={send.isPending}>
          {last ? (send.isPending ? t('report.sending') : t('report.send')) : t('report.continue')}
        </Button>
      </form>
    </main>
  )
}
