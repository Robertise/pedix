import { useTranslation } from 'react-i18next'

/**
 * Reminder shown when the selected child profile has not had its weight or details updated for 30 days or more.
 * A soft tinted panel with two plain actions: update now, or hide it for this profile.
 */
export default function StaleProfileBanner({ profile, daysStale, onUpdateWeight, onDismiss }) {
  const { t } = useTranslation()
  if (!profile) return null

  return (
    <div role="status" className="flex w-full flex-col items-start gap-3 rounded-xl border border-outline-variant bg-soon-container p-4 text-on-surface sm:flex-row sm:items-center">
      <span className="material-symbols-outlined text-[22px] text-soon" aria-hidden="true">monitor_weight</span>
      <div className="flex min-w-0 flex-1 flex-col gap-0.5">
        <p className="text-label-md text-on-surface">
          {t('stale.title', { name: profile.nickname })}
          <span className="ml-2 rounded-full bg-surface-container-lowest px-2 py-0.5 text-label-sm font-normal text-on-surface-variant">
            {t('stale.daysAgo', { count: daysStale })}
          </span>
        </p>
        <p className="text-body-sm text-on-surface-variant">{t('stale.body')}</p>
      </div>
      <div className="flex shrink-0 items-center gap-2 self-end sm:self-center">
        <button
          type="button"
          onClick={onDismiss}
          className="rounded-lg px-3 py-2 text-label-md text-on-surface-variant transition-colors hover:bg-surface-container-lowest focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
        >
          {t('stale.later')}
        </button>
        <button
          type="button"
          onClick={onUpdateWeight}
          className="inline-flex items-center gap-1.5 rounded-full bg-primary px-4 py-2 text-label-md text-on-primary transition-colors hover:bg-surface-tint focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
        >
          <span className="material-symbols-outlined text-[18px]" aria-hidden="true">edit</span>
          {t('stale.update')}
        </button>
      </div>
    </div>
  )
}
