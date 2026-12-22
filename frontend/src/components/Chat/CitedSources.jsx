import { useTranslation } from 'react-i18next'

/** The guidelines behind the answer, as small labels. A source used by several passages is listed once. */
export default function CitedSources({ sources }) {
  const { t } = useTranslation()
  const labels = [...new Set((sources || []).map((s) =>
    [s.source_authority, s.text_snippet || s.content_type || t('sources.fallback')].filter(Boolean).join(': ')))]
  if (labels.length === 0) return null

  return (
    <section className="flex flex-wrap items-center gap-2" aria-label={t('sources.title')}>
      <h4 className="text-body-sm font-medium text-on-surface-variant [font-family:var(--font-body)]">{t('sources.title')}</h4>
      {labels.map((label) => (
        <span key={label} title={label} className="inline-flex min-w-0 max-w-full items-center gap-1.5 rounded-full border border-outline-variant bg-surface px-3 py-1 text-label-sm font-normal leading-5 text-on-surface">
          <span className="material-symbols-outlined shrink-0 text-[16px] text-primary" aria-hidden="true">menu_book</span>
          <span className="truncate">{label}</span>
        </span>
      ))}
    </section>
  )
}
