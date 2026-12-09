import { useTranslation } from 'react-i18next'

const URGENCY_CONFIG = {
  emergency: { icon: 'warning', bg: 'bg-error', text: 'text-on-error' },
  urgent:    { icon: 'priority_high', bg: 'bg-[#FFB4A1]', text: 'text-[#650B00]'  },
  soon:      { icon: 'schedule', bg: 'bg-tertiary', text: 'text-on-tertiary'  },
  routine:   { icon: 'check_circle', bg: 'bg-primary-container', text: 'text-on-primary-container'  },
  self_care: { icon: 'home', bg: 'bg-surface-variant', text: 'text-on-surface-variant'  },
}

export default function UrgencyBadge({ level }) {
  const { t } = useTranslation()
  const config = URGENCY_CONFIG[level] || URGENCY_CONFIG.routine

  return (
    <div className={`inline-flex items-center gap-xs px-sm py-[4px] rounded-full ${config.bg} ${config.text} w-fit`}>
      <span className="material-symbols-outlined text-[16px]">{config.icon}</span>
      <span className="text-label-sm font-label-sm font-bold tracking-wider">{t(`urgency.${URGENCY_CONFIG[level] ? level : 'routine'}`)}</span>
    </div>
  )
}
