import { MapPin } from 'lucide-react'
import { useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { PinPicker, type Pin } from '@/components/map/PinPicker'
import { ConfidenceBar } from '@/components/metrics'
import { Button } from '@/components/ui/button'
import type { RequestDetail } from '@/lib/api/types'
import { cn } from '@/lib/cn'
import { EVIDENCE_FIELD, geocodeSource, highlightSegments, reviewReason } from './evidence'
import { useDecision } from './queries'
import { notify } from './toast'
import { urgencyReason } from '@/lib/serverText'

/** What the AI made of the message, and why it asked for a person to look. */
export function ExplainPanel({ request }: { request: RequestDetail }) {
  const { t } = useTranslation()
  const decide = useDecision()
  const [fixing, setFixing] = useState(false)
  const [pin, setPin] = useState<Pin | null>(null)
  const segments = useMemo(
    () => highlightSegments(request.description ?? '', request.ai_evidence),
    [request.description, request.ai_evidence],
  )
  const used = [...new Set(segments.flatMap((s) => (s.field ? [s.field] : [])))]
  const source = request.geocode_source ? geocodeSource(request.geocode_source) : null

  const startFixing = () => {
    setPin(
      request.lat != null && request.lng != null ? { lat: request.lat, lng: request.lng } : null,
    )
    setFixing(true)
  }
  const save = () => {
    if (!pin) return
    decide.mutate(
      { kind: 'edit', id: request.id, patch: { version: request.version, ...pin } },
      {
        onSuccess: () => {
          notify(t('explain.corrected'))
          setFixing(false)
        },
        onError: (error) => notify(error.message, 'error'),
      },
    )
  }

  return (
    <section aria-label={t('explain.title')} data-testid="explain-panel" className="space-y-3">
      <h3 className="text-xs font-medium text-dim">{t('explain.title')}</h3>

      <blockquote className="rounded-control border border-line bg-bg/40 p-2 text-sm leading-relaxed whitespace-pre-wrap">
        {segments.map((s, i) =>
          s.field ? (
            <mark
              key={i}
              data-field={s.field}
              title={EVIDENCE_FIELD[s.field]?.label}
              className={cn(
                'rounded-sm border-b-2 px-0.5 text-inherit',
                EVIDENCE_FIELD[s.field]?.mark,
              )}
            >
              {s.text}
            </mark>
          ) : (
            <span key={i}>{s.text}</span>
          ),
        )}
      </blockquote>
      {used.length > 0 ? (
        <ul
          className="flex flex-wrap gap-x-3 gap-y-1 text-xs text-dim"
          aria-label={t('explain.key')}
        >
          {used.map((field) => (
            <li key={field} className="flex items-center gap-1">
              <span
                aria-hidden
                className={cn('size-2.5 rounded-sm border-b-2', EVIDENCE_FIELD[field]?.mark)}
              />
              {EVIDENCE_FIELD[field]?.label}
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-xs text-dim">{t('explain.noQuotes')}</p>
      )}

      <div className="space-y-2">
        <ConfidenceBar label={t('explain.understanding')} value={request.ai_confidence} />
        <ConfidenceBar label={t('explain.location')} value={request.geocode_confidence} />
        <div className="flex items-center justify-between gap-2 text-xs text-dim">
          <span>
            {source ?? (request.lat == null ? t('explain.noLocation') : t('explain.noSource'))}
          </span>
          {!fixing && (
            <Button variant="outline" size="sm" onClick={startFixing}>
              <MapPin aria-hidden className="size-3.5" />
              {t('explain.fix')}
            </Button>
          )}
        </div>
        {fixing && (
          <div className="space-y-2" data-testid="fix-location">
            <p className="text-xs text-dim">{t('explain.dragPin')}</p>
            <PinPicker value={pin} onChange={setPin} height={200} />
            <div className="flex gap-2">
              <Button size="sm" disabled={!pin || decide.isPending} onClick={save}>
                {decide.isPending ? t('common.saving') : t('explain.save')}
              </Button>
              <Button variant="outline" size="sm" onClick={() => setFixing(false)}>
                {t('common.cancel')}
              </Button>
            </div>
          </div>
        )}
      </div>

      {request.urgency_reasons.length > 0 && (
        <div>
          <p className="mb-1 text-xs text-dim">{t('explain.whyUrgency')}</p>
          <ul className="flex flex-wrap gap-1.5" aria-label={t('explain.whyUrgencyShort')}>
            {request.urgency_reasons.map((reason) => (
              <li key={reason} className="rounded-full border border-line px-2 py-0.5 text-xs">
                {urgencyReason(reason)}
              </li>
            ))}
          </ul>
        </div>
      )}

      {request.review_reasons.length > 0 && (
        <div>
          <p className="mb-1 text-xs text-dim">
            {request.status === 'needs_review' ? t('explain.whyWaiting') : t('explain.whyAsked')}
          </p>
          <ul className="flex flex-wrap gap-1.5" aria-label={t('explain.whyReview')}>
            {request.review_reasons.map((key) => {
              const reason = reviewReason(key)
              return (
                <li
                  key={key}
                  title={reason.hint}
                  className="rounded-full border border-medium/50 px-2 py-0.5 text-xs text-medium-ink"
                >
                  {reason.label}
                </li>
              )
            })}
          </ul>
        </div>
      )}
    </section>
  )
}
