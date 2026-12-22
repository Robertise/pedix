import { useTranslation } from 'react-i18next'
import { useAppStore } from '../../store/appStore'
import { formatReset } from './usageLimit'

/**
 * Shown above the message box when the backend refuses a message because a usage limit is reached: which limit it is,
 * when to try again, and the emergency number, because the parent may be waiting for an answer about a sick child.
 */
export default function UsageLimitNotice({ limit }) {
  const { t, i18n } = useTranslation()
  const { triggerChatReset } = useAppStore()
  const time = formatReset(limit.resetsAt, i18n.language)
  const daily = limit.scope === 'user_day' || limit.scope === 'global_day'

  return (
    <div role="alert" className="flex w-full items-start gap-3 rounded-2xl border border-outline-variant bg-soon-container p-4 text-left text-on-surface">
      <span className="material-symbols-outlined text-[22px] text-soon" aria-hidden="true">schedule</span>
      <div className="flex min-w-0 flex-1 flex-col gap-1">
        <p className="text-label-md text-on-surface">{t(`chat.limit.${limit.scope}.title`)}</p>
        <p className="text-body-sm text-on-surface-variant">
          {t(`chat.limit.${limit.scope}.body`, { count: limit.seconds ?? 60 })}
          {daily && time && ` ${t('chat.limit.resetsAt', { time })}`}
        </p>
        <p className="text-body-sm text-on-surface">{t('welcome.banner')}</p>
        {limit.scope === 'session' && (
          <button
            type="button"
            onClick={triggerChatReset}
            className="mt-1 self-start rounded-full bg-primary px-4 py-2 text-label-md text-on-primary transition-colors hover:bg-surface-tint focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
          >
            {t('nav.newChat')}
          </button>
        )}
      </div>
    </div>
  )
}
