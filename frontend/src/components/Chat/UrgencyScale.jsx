import { useTranslation } from 'react-i18next'
import { URGENCY_LEVELS, URGENCY_STYLE } from './urgency'

/**
 * The five levels of care as one scale, calm on the left and urgent on the right.
 * `current` marks the level an answer landed on; without it the scale is just the legend.
 */
export default function UrgencyScale({ current = null }) {
  const { t } = useTranslation()
  return (
    <ol className="grid grid-cols-5 gap-1.5 sm:gap-2" aria-label={t('welcome.scale.title')}>
      {URGENCY_LEVELS.map((level, i) => {
        const active = current === level
        return (
          <li key={level} className="flex flex-col gap-1.5" aria-current={active ? 'true' : undefined}>
            <span
              aria-hidden="true"
              className={`h-1.5 w-full rounded-full transition-[opacity,transform] duration-500 ${URGENCY_STYLE[level].dot} ${current && !active ? 'opacity-25' : ''} ${active ? 'scale-y-150' : ''}`}
            />
            <span className={`text-[11px] leading-tight transition-colors duration-500 min-[430px]:text-label-sm min-[430px]:leading-tight ${active ? 'font-semibold text-on-surface' : 'text-on-surface-variant'}`}>
              {t(`urgency.${level}`)}
            </span>
            <span className="sr-only">{i + 1} / 5</span>
          </li>
        )
      })}
    </ol>
  )
}
