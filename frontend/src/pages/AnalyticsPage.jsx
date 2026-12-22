import { useNavigate } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import AnalyticsDashboard from '../components/Admin/AnalyticsDashboard'
import { BTN_ICON } from '../components/ui/classes'

export default function AnalyticsPage() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  return (
    <main className="flex h-full flex-1 flex-col overflow-y-auto bg-background">
      <div className="mx-auto w-full max-w-6xl px-4 py-6 sm:px-6 sm:py-10">
        <div className="mb-6 flex items-center gap-3">
          <button type="button" onClick={() => navigate('/chat')} className={`${BTN_ICON} -ml-1.5`} aria-label={t('analytics.back')} title={t('analytics.back')}>
            <span className="material-symbols-outlined text-[20px]" aria-hidden="true">arrow_back</span>
          </button>
          <h1 className="text-headline-md text-on-surface">{t('analytics.title')}</h1>
        </div>
        <AnalyticsDashboard />
      </div>
    </main>
  )
}
