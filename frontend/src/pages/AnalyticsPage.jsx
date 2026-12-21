import AnalyticsDashboard from '../components/Admin/AnalyticsDashboard'
import { useNavigate } from 'react-router-dom'
import { BTN_ICON } from '../components/ui/classes'

export default function AnalyticsPage() {
  const navigate = useNavigate()

  return (
    <main className="flex h-full flex-1 flex-col overflow-y-auto bg-background">
      <div className="mx-auto w-full max-w-6xl px-4 py-6 sm:px-6 sm:py-10">
        <div className="mb-6 flex items-center gap-2">
          <button type="button" onClick={() => navigate('/chat')} className={BTN_ICON} aria-label="Back to chat">
            <span className="material-symbols-outlined text-[20px]" aria-hidden="true">arrow_back</span>
          </button>
          <h1 className="text-headline-sm text-on-surface sm:text-headline-md">System analytics</h1>
        </div>
        <AnalyticsDashboard />
      </div>
    </main>
  )
}
