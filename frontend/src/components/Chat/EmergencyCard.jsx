import ReactMarkdown from 'react-markdown'
import { useTranslation } from 'react-i18next'
import { PROSE } from './AnswerCard'
import UrgencyBadge from './UrgencyBadge'
import { emergencyNumbers } from './emergencyNumbers'
import { splitHeadline } from './headline'
import { URGENCY_STYLE } from './urgency'

/** An emergency: the call button comes before everything else, because reading can wait. */
export default function EmergencyCard({ response }) {
  const { t, i18n } = useTranslation()
  const { headline, body } = splitHeadline(response.parent_message)
  const reason = response.reason || headline
  const actions = response.care_pathway?.immediate_actions
  return (
    <article role="alert" className="overflow-hidden rounded-3xl border-2 border-emergency bg-surface shadow-soft">
      <header className="level-wash flex flex-col items-start gap-2.5 px-5 pb-4 pt-5 sm:px-6" style={{ '--wash': URGENCY_STYLE.emergency.wash }}>
        <UrgencyBadge level="emergency" size="lg" />
        <h3 className="text-[23px] font-semibold leading-snug text-on-surface">{t('chat.callEmergency')}</h3>
        {reason && <p className="text-body-md text-on-surface">{reason}</p>}
        <div className="mt-2 flex flex-wrap gap-2">
          {emergencyNumbers(i18n.language).map(({ number, place }) => (
            <a
              key={number}
              href={`tel:${number}`}
              className="inline-flex h-[50px] items-center gap-2 rounded-full bg-emergency px-6 text-[17px] font-semibold text-on-error transition-[filter,transform] hover:brightness-110 active:scale-[0.98] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-emergency"
            >
              <span className="material-symbols-outlined text-[22px]" aria-hidden="true">call</span>
              {t('chat.call', { number })}{place && ` (${place})`}
            </a>
          ))}
        </div>
      </header>
      {(body || actions?.length > 0) && (
        <div className="flex flex-col gap-4 px-5 pb-5 sm:px-6 sm:pb-6">
          {body && <div className={PROSE}><ReactMarkdown>{body}</ReactMarkdown></div>}
          {actions?.length > 0 && (
            <section>
              <h4 className="mb-2 text-[15.5px] font-semibold text-emergency">{t('chat.doRightNow')}</h4>
              <ol className="ml-5 list-decimal space-y-2 text-body-md text-on-surface">
                {actions.map((action, i) => <li key={i} className="pl-1">{action}</li>)}
              </ol>
            </section>
          )}
        </div>
      )}
    </article>
  )
}
