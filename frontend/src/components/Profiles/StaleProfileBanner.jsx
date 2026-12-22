import { useTranslation } from 'react-i18next'

/**
 * One thin line above the chat when the selected child's details are 30 days old or more, because weight and age change
 * the guidance. Two actions: update now, or hide it for this profile.
 */
export default function StaleProfileBanner({ profile, daysStale, onUpdateWeight, onDismiss }) {
  const { t } = useTranslation()
  if (!profile) return null

  return (
    <div role="status" className="shrink-0 border-b border-outline-variant bg-accent-wash px-4 py-1.5 md:px-8">
      <div className="mx-auto flex w-full max-w-[47.5rem] items-center gap-2.5 text-body-sm text-on-surface">
        <span className="material-symbols-outlined shrink-0 text-[20px] text-primary" aria-hidden="true">monitor_weight</span>
        <p className="min-w-0 flex-1">{t('stale.line', { name: profile.nickname, count: daysStale })}</p>
        <button
          type="button"
          onClick={onUpdateWeight}
          className="shrink-0 rounded-full px-3 py-1.5 text-label-md text-primary transition-colors hover:bg-primary-container focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
        >
          {t('stale.update')}
        </button>
        <button
          type="button"
          onClick={onDismiss}
          aria-label={t('stale.later')}
          title={t('stale.later')}
          className="flex size-8 shrink-0 items-center justify-center rounded-full text-on-surface-variant transition-colors hover:bg-primary-container focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
        >
          <span className="material-symbols-outlined text-[18px]" aria-hidden="true">close</span>
        </button>
      </div>
    </div>
  )
}
