import { useTranslation } from 'react-i18next'
import { URGENCY_STYLE } from './urgency'

export default function UrgencyBadge({ level, size = 'md' }) {
  const { t } = useTranslation()
  const key = URGENCY_STYLE[level] ? level : 'routine'
  const style = URGENCY_STYLE[key]
  const pad = { sm: 'px-2 py-0.5 text-[12px] leading-4', md: 'px-3 py-1 text-label-sm', lg: 'px-3.5 py-1.5 text-label-md' }[size]

  return (
    <span className={`inline-flex items-center ${size === 'sm' ? 'gap-1' : 'gap-1.5'} whitespace-nowrap rounded-full font-semibold w-fit ${pad} ${style.tone}`}>
      <span className={`material-symbols-outlined ${size === 'sm' ? 'text-[14px]' : 'text-[16px]'}`} aria-hidden="true">{style.icon}</span>
      {t(`urgency.${key}`)}
    </span>
  )
}
