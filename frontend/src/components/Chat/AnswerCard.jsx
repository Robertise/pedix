import ReactMarkdown from 'react-markdown'
import { useTranslation } from 'react-i18next'
import CitedSources from './CitedSources'
import PreVisitChecklist from './PreVisitChecklist'
import UrgencyBadge from './UrgencyBadge'
import UrgencyScale from './UrgencyScale'
import { splitHeadline } from './headline'
import { URGENCY_STYLE } from './urgency'
import { reactionLabel } from '../../i18n/meddra'

/** Text written by the model, rendered from markdown. */
export const PROSE = 'space-y-3 text-body-md text-on-surface [&_a]:text-primary [&_a]:underline [&_li]:mt-1 [&_li]:pl-1 [&_ol]:ml-5 [&_ol]:list-decimal [&_strong]:font-semibold [&_ul]:ml-5 [&_ul]:list-disc'

/** A titled list inside a card: what to do (plain) or when to seek care (warning). */
function PointList({ title, items, warning = false }) {
  if (!items?.length) return null
  return (
    <section className={`rounded-2xl px-4 py-3.5 ${warning ? 'bg-emergency-container' : 'bg-surface-container-low'}`}>
      <h4 className={`mb-2 text-[15.5px] font-semibold leading-snug ${warning ? 'text-emergency' : 'text-on-surface'}`}>{title}</h4>
      <ul className="space-y-2">
        {items.map((item, i) => (
          <li key={i} className="flex items-start gap-2.5 text-body-sm text-on-surface">
            <span className={`material-symbols-outlined mt-px shrink-0 text-[18px] ${warning ? 'text-emergency' : 'text-primary'}`} aria-hidden="true">
              {warning ? 'warning' : 'check_circle'}
            </span>
            <span className="min-w-0">{item}</span>
          </li>
        ))}
      </ul>
    </section>
  )
}

/** Side effects reported for the medicine the parent named, from OpenFDA. */
function MedicineSafety({ fda }) {
  const { t, i18n } = useTranslation()
  if (!fda || !(fda.drug_name || fda.error || fda.top_reactions)) return null
  return (
    <section className="flex flex-col gap-2 rounded-2xl bg-surface-container-low px-4 py-3.5 text-body-sm text-on-surface-variant">
      <h4 className="flex items-center gap-2 text-[15.5px] font-semibold leading-snug text-on-surface">
        <span className="material-symbols-outlined text-[20px] text-primary" aria-hidden="true">medication</span>
        {t('chat.fdaTitle', { drug: fda.drug_name })}
      </h4>
      {fda.error ? (
        <p>{i18n.language === 'vi' ? t('chat.fdaError') : fda.error}</p>
      ) : fda.top_reactions?.length > 0 ? (
        <>
          <p>{t('chat.fdaTop', { total: fda.total_pediatric_reports })}</p>
          <div className="flex flex-wrap gap-1.5">
            {fda.top_reactions.map((rx) => (
              <span key={rx.reaction} className="rounded-full bg-surface px-2.5 py-1 text-label-sm font-normal text-on-surface">
                {reactionLabel(rx.reaction, i18n.language)} ({rx.count})
              </span>
            ))}
          </div>
        </>
      ) : (
        <p>{t('chat.fdaNone')}</p>
      )}
      <p className="text-label-sm font-normal leading-5">{t('chat.fdaDisclaimer')}</p>
    </section>
  )
}

/**
 * The conclusion of a triage: the level first, then what it means and what to do. The title is the opening bold
 * sentence of the answer; when there is none, the recommended place of care takes its place.
 */
export default function AnswerCard({ response }) {
  const { t } = useTranslation()
  const { urgency_level: level, care_pathway: care, parent_message: message } = response
  // The graph pipeline's Communicator writes the parent-facing text; the legacy pipeline shows its clinical reasoning.
  const written = response.reasoning_trace?.graph ? message : null
  const { headline, body } = splitHeadline(written || care?.clinical_reasoning)
  const why = written ? care?.clinical_reasoning : null
  const place = care?.care_setting && t(`careSetting.${care.care_setting}`, { defaultValue: care.care_setting })
  const tint = URGENCY_STYLE[level]?.wash || ''

  return (
    <article className="overflow-hidden rounded-3xl border border-outline-variant bg-surface shadow-soft">
      <header className={`flex flex-col items-start gap-2.5 bg-gradient-to-b to-transparent px-5 pb-3 pt-5 sm:px-6 ${tint}`}>
        {level && <UrgencyBadge level={level} size="lg" />}
        {(headline || place) && <h3 className="text-[21px] font-semibold leading-snug text-on-surface">{headline || place}</h3>}
        {headline && place && (
          <p className="flex items-center gap-1.5 text-body-sm text-on-surface-variant">
            <span className="material-symbols-outlined text-[18px]" aria-hidden="true">local_hospital</span>
            <span>{t('chat.careSetting')}: <strong className="font-semibold text-on-surface">{place}</strong></span>
          </p>
        )}
      </header>

      <div className="flex flex-col gap-5 px-5 pb-5 pt-2 sm:px-6 sm:pb-6">
        {level && <UrgencyScale current={level} compact />}
        {body && <div className={PROSE}><ReactMarkdown>{body}</ReactMarkdown></div>}
        {why && <p className="text-body-sm text-on-surface-variant">{why}</p>}
        <div className="grid gap-3 sm:grid-cols-2 [&>*:only-child]:col-span-full">
          <PointList title={t('chat.whatYouCanDo')} items={care?.immediate_actions} />
          <PointList title={t('chat.warningSigns')} items={response.warning_signs} warning />
        </div>
        <MedicineSafety fda={care?.medication_safety} />
        <PreVisitChecklist items={response.pre_visit_checklist} />
        <CitedSources sources={response.cited_sources} />
        <p className="border-t border-outline-variant pt-4 text-label-sm font-normal leading-5 text-on-surface-variant">{t('chat.notDiagnosis')}</p>
      </div>
    </article>
  )
}
