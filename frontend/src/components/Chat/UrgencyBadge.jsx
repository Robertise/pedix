import { useTranslation } from 'react-i18next'
import { URGENCY_STYLE } from './urgency'

export default function UrgencyBadge({ level, size = 'md' }) {
  const { t } = useTranslation()
  const key = URGENCY_STYLE[level] ? level : 'routine'
  const style = URGENCY_STYLE[key]
  const pad = size === 'lg' ? 'px-3.5 py-1.5 text-label-md' : 'px-3 py-1 text-label-sm'

  return (
    <span className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full font-semibold w-fit ${pad} ${style.tone}`}>
      <span className="material-symbols-outlined text-[16px]" aria-hidden="true">{style.icon}</span>
      {t(`urgency.${key}`)}
    </span>
  )
}
