import { useTranslation } from 'react-i18next'

const AUTHORITY_ICONS = {
  WHO: 'public',
  NICE: 'health_metrics',
  CDC: 'shield',
  AAP: 'child_care',
}

export default function CitedSources({ sources }) {
  const { t } = useTranslation()
  if (!sources || sources.length === 0) return null

  return (
    <section className="flex flex-col gap-2 border-t border-outline-variant pt-3">
      <h4 className="flex items-center gap-2 text-label-md text-on-surface">
        <span className="material-symbols-outlined text-[18px] text-on-surface-variant" aria-hidden="true">menu_book</span>
        {t('sources.title')}
      </h4>
      <ul className="grid grid-cols-1 gap-2 md:grid-cols-2">
        {sources.map((source, idx) => (
          <li key={source.chunk_id || idx} className="flex min-w-0 items-center gap-3 rounded-xl border border-outline-variant bg-surface-container-lowest px-3 py-2">
            <span className="flex size-8 shrink-0 items-center justify-center rounded-full bg-accent-wash">
              <span className="material-symbols-outlined text-[16px] text-primary" aria-hidden="true">
                {AUTHORITY_ICONS[source.source_authority] || 'menu_book'}
              </span>
            </span>
            <span className="flex min-w-0 flex-col">
              <span className="text-label-sm text-on-surface">{source.source_authority}</span>
              <span className="truncate text-label-sm font-normal text-on-surface-variant" title={source.text_snippet || source.content_type}>
                {source.text_snippet || source.content_type || t('sources.fallback')}
              </span>
            </span>
          </li>
        ))}
      </ul>
    </section>
  )
}
