import { useTranslation } from 'react-i18next'
import { Outlet, useLocation } from 'react-router'
import { OfflineBanner } from '@/components/feedback'

/** Lets a keyboard user jump past the header to the page itself. */
function SkipLink() {
  const { t } = useTranslation()
  return (
    <a
      href="#main"
      onClick={(event) => {
        event.preventDefault()
        const main = document.querySelector('main')
        main?.setAttribute('tabindex', '-1')
        main?.focus()
      }}
      className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-[100] focus:rounded-control focus:bg-accent focus:px-3 focus:py-2 focus:text-accent-ink"
    >
      {t('common.skipToContent')}
    </a>
  )
}

export function Root() {
  const { pathname } = useLocation()
  return (
    <>
      <SkipLink />
      {/* The volunteer app and the camp screen say more in banners of their own. */}
      {!/^\/(volunteer|camp)/.test(pathname) && <OfflineBanner />}
      <Outlet />
    </>
  )
}
