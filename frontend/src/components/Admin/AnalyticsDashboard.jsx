import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { analyticsApi } from '../../api/client'
import { formatDate } from '../../utils/format'
import { URGENCY_LEVELS, URGENCY_STYLE } from '../Chat/urgency'
import { CARD } from '../ui/classes'

const PERIODS = [7, 30, 90]
const LEVELS = [...URGENCY_LEVELS].reverse()
const AGE_GROUPS = ['newborn', 'young_infant', 'infant', 'toddler', 'preschool', 'unknown']
const CARD_TITLE = 'mb-4 text-[17px] font-semibold leading-snug text-on-surface'

/** Counts as rows of the given order; keys the order does not know come last, the biggest first. */
function rowsOf(data, order = []) {
  const rank = (key) => (order.includes(key) ? order.indexOf(key) : order.length)
  return Object.entries(data || {}).sort((a, b) => rank(a[0]) - rank(b[0]) || b[1] - a[1])
}

/** One card listing a distribution as label, count and share. */
function Distribution({ title, rows, labelOf, colorOf = () => 'bg-primary', className = '' }) {
  const { t, i18n } = useTranslation()
  const total = rows.reduce((sum, [, count]) => sum + count, 0)
  return (
    <section className={`${CARD} ${className}`}>
      <h2 className={CARD_TITLE}>{title}</h2>
      {rows.length === 0 && <p className="text-body-sm text-on-surface-variant">{t('analytics.noData')}</p>}
      <ul className="flex flex-col gap-3.5">
        {rows.map(([key, count]) => {
          const share = total > 0 ? count / total : 0
          return (
            <li key={key} className="flex flex-col gap-1.5">
              <div className="flex items-baseline justify-between gap-3 text-body-sm">
                <span className="text-on-surface">{labelOf(key)}</span>
                <span className="tabular shrink-0 text-on-surface-variant">
                  <span className="font-semibold text-on-surface">{count.toLocaleString(i18n.language)}</span>
                  {' · '}{share.toLocaleString(i18n.language, { style: 'percent' })}
                </span>
              </div>
              <div className="h-2 overflow-hidden rounded-full bg-surface-container" aria-hidden="true">
                <div className={`h-full rounded-full transition-[width] duration-700 ease-out ${colorOf(key)}`} style={{ width: `${share * 100}%` }} />
              </div>
            </li>
          )
        })}
      </ul>
    </section>
  )
}

export default function AnalyticsDashboard() {
  const { t, i18n } = useTranslation()
  const [days, setDays] = useState(PERIODS[0])
  const [result, setResult] = useState(null)      // { days, summary, documents } or { days, failed }

  useEffect(() => {
    let alive = true
    Promise.all([analyticsApi.getSummary(days), analyticsApi.getDocuments()])
      .then(([summary, documents]) => { if (alive) setResult({ days, summary: summary.data, documents: documents.data }) })
      .catch((err) => {
        console.error('Failed to load analytics', err)
        if (alive) setResult({ days, failed: true })
      })
    return () => { alive = false }
  }, [days])

  const stale = result?.days !== days
  const label = (group) => (key) => t(`analytics.${group}.${key}`, { defaultValue: key.replaceAll('_', ' ') })
  const summary = result?.summary
  const symptoms = Object.entries(summary?.top_symptoms || {})

  return (
    <div className="flex flex-col gap-5">
      <div role="group" aria-label={t('analytics.period')} className="flex w-fit gap-1 rounded-full bg-surface-container p-1">
        {PERIODS.map((n) => (
          <button
            key={n}
            type="button"
            aria-pressed={days === n}
            onClick={() => setDays(n)}
            className={`h-9 rounded-full px-4 text-label-md transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary ${days === n ? 'bg-surface text-on-surface shadow-soft' : 'text-on-surface-variant hover:text-on-surface'}`}
          >
            {t('analytics.lastDays', { days: n })}
          </button>
        ))}
      </div>

      {!result && (
        <div className="flex justify-center py-16">
          <span className="material-symbols-outlined animate-spin text-[40px] text-primary" aria-hidden="true">progress_activity</span>
        </div>
      )}
      {result?.failed && !stale && <p role="alert" className="rounded-3xl bg-surface-container-low px-6 py-14 text-center text-body-md text-on-surface">{t('analytics.loadFailed')}</p>}

      {summary && (
        <div className={`flex flex-col gap-5 transition-opacity ${stale ? 'opacity-50' : ''}`} aria-busy={stale}>
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
            <section className={`${CARD} flex flex-col justify-between gap-6 md:max-lg:col-span-2`}>
              <h2 className="text-[17px] font-semibold leading-snug text-on-surface">{t('analytics.total')}</h2>
              <p>
                <span className="block font-headline-sm text-[64px] font-semibold leading-none tracking-tight tabular text-on-surface">{(summary.queries_total || 0).toLocaleString(i18n.language)}</span>
                <span className="mt-2 block text-body-sm text-on-surface-variant">{t('analytics.inPeriod', { days: result.days })}</span>
              </p>
            </section>
            <Distribution
              title={t('analytics.urgency')}
              rows={rowsOf(summary.urgency_distribution, LEVELS)}
              labelOf={(key) => (key === 'n/a' ? t('analytics.level.none') : t(`urgency.${key}`, { defaultValue: key }))}
              colorOf={(key) => URGENCY_STYLE[key]?.dot || 'bg-outline'}
            />
            <Distribution title={t('analytics.age')} rows={rowsOf(summary.age_group_distribution, AGE_GROUPS)} labelOf={label('ageGroup')} />
            <Distribution title={t('analytics.intent')} rows={rowsOf(summary.intent_distribution)} labelOf={label('kind')} />
            <section className={`${CARD} lg:col-span-2`}>
              <h2 className={CARD_TITLE}>{t('analytics.symptoms')}</h2>
              {symptoms.length === 0 ? (
                <p className="text-body-sm text-on-surface-variant">{t('analytics.noData')}</p>
              ) : (
                <ul className="flex flex-wrap gap-2">
                  {symptoms.map(([word, count]) => (
                    <li key={word} className="flex items-center gap-2 rounded-full border border-outline-variant bg-surface py-1.5 pl-4 pr-1.5 text-body-sm text-on-surface">
                      {word}
                      <span className="tabular rounded-full bg-primary-container px-2.5 py-0.5 text-label-sm text-on-primary-container">{count.toLocaleString(i18n.language)}</span>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </div>

          <section className={`${CARD} !p-0`}>
            <h2 className={`${CARD_TITLE} !mb-0 px-5 pb-3 pt-5 sm:px-6`}>{t('analytics.documents')}</h2>
            {result.documents.length === 0 ? (
              <p className="px-5 pb-6 text-body-sm text-on-surface-variant sm:px-6">{t('analytics.noDocuments')}</p>
            ) : (
              <div className="overflow-x-auto pb-2">
                <table className="w-full border-collapse text-left text-body-sm text-on-surface">
                  <thead>
                    <tr className="border-b border-outline-variant text-on-surface-variant">
                      {['name', 'authority', 'chunks', 'date', 'status'].map((col) => (
                        <th key={col} scope="col" className={`whitespace-nowrap px-3 py-2.5 font-normal first:pl-5 last:pr-5 sm:first:pl-6 sm:last:pr-6 ${col === 'chunks' ? 'text-right' : ''}`}>{t(`analytics.col.${col}`)}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {result.documents.map((doc) => (
                      <tr key={doc.doc_id} className="border-b border-outline-variant last:border-0">
                        <td className="min-w-[14rem] break-words py-3 pl-5 pr-3 font-medium sm:pl-6">{doc.filename}</td>
                        <td className="px-3 py-3">{doc.source_authority}</td>
                        <td className="tabular px-3 py-3 text-right">{doc.chunk_count?.toLocaleString(i18n.language)}</td>
                        <td className="whitespace-nowrap px-3 py-3">{formatDate(doc.upload_date, i18n.language)}</td>
                        <td className="py-3 pl-3 pr-5 sm:pr-6">
                          <span className={`whitespace-nowrap rounded-full px-3 py-1 text-label-sm ${doc.status === 'complete' ? 'bg-self-care-container text-self-care' : 'bg-error-container text-on-error-container'}`}>
                            {t(`analytics.docStatus.${doc.status}`, { defaultValue: doc.status })}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </div>
      )}
    </div>
  )
}
