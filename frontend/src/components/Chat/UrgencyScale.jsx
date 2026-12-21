import { useTranslation } from 'react-i18next'
import { URGENCY_LEVELS, URGENCY_STYLE } from './urgency'

/**
 * The five levels of care as one scale, calm on the left and urgent on the right.
 * `current` marks the level an answer landed on; without it the scale is just the legend.
 */
export default function UrgencyScale({ current = null, compact = false }) {
  const { t } = useTranslation()
  return (
    <ol className="grid grid-cols-5 gap-1.5 sm:gap-2" aria-label={t('welcome.scale.title')}>
      {URGENCY_LEVELS.map((level, i) => {
        const style = URGENCY_STYLE[level]
        const active = current === level
        return (
          <li key={level} className="flex flex-col gap-1.5" aria-current={active ? 'true' : undefined}>
            <span className={`h-1.5 rounded-full ${style.dot} ${current && !active ? 'opacity-25' : ''}`} />
            <span className={`text-label-sm leading-tight ${active ? 'font-semibold text-on-surface' : 'text-on-surface-variant'}`}>
              {t(`urgency.${level}`)}
            </span>
            {!compact && (
              <span className="hidden sm:block text-[12px] leading-snug text-on-surface-variant/80">{t(`urgencyHint.${level}`)}</span>
            )}
            <span className="sr-only">{i + 1} / 5</span>
          </li>
        )
      })}
    </ol>
  )
}
