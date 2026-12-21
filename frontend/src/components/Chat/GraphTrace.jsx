import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import UrgencyBadge from './UrgencyBadge'
import {
  GRAPH_NODE_ICONS, barWidths, chainOf, formatMs, stripId, timelineRows,
} from './graphTrace'

const DATA_URL = `${import.meta.env.BASE_URL}ontology/pedonto.graph.json`

// One shared request for the ontology labels (rules and classifications only have ids in the trace).
let labelsPromise = null
function loadLabels() {
  if (!labelsPromise) {
    labelsPromise = fetch(DATA_URL)
      .then((r) => (r.ok ? r.json() : { nodes: [] }))
      .then((d) => new Map(d.nodes.map((n) => [n.id, n])))
      .catch(() => new Map())
  }
  return labelsPromise
}

function useOntologyLabels() {
  const [labels, setLabels] = useState(new Map())
  useEffect(() => {
    let alive = true
    loadLabels().then((m) => alive && setLabels(m))
    return () => { alive = false }
  }, [])
  return labels
}

/** Per-agent timeline (one row per graph node) plus the ontology chain that led to the urgency level. */
export default function GraphTrace({ trace }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language === 'vi' ? 'vi' : 'en'
  const labels = useOntologyLabels()
  const rows = timelineRows(trace)
  const widths = barWidths(rows)
  const chain = chainOf(trace)

  return (
    <div className="flex flex-col gap-md">
      {chain && <Summary chain={chain} />}

      <div className="flex flex-col gap-sm" data-testid="agent-timeline">
        <h4 className="text-[11px] font-bold uppercase tracking-widest text-on-surface-variant">{t('trace.graph.timeline')}</h4>
        {rows.map((row, i) => (
          <div key={`${row.node}-${i}`} className="flex gap-sm items-start">
            <div className="w-8 h-8 rounded-full bg-surface-variant/50 dark:bg-surface-container-high flex items-center justify-center shrink-0 shadow-sm">
              <span className="material-symbols-outlined text-[16px] text-primary">{GRAPH_NODE_ICONS[row.node] || 'circle'}</span>
            </div>
            <div className="flex-1 min-w-0">
              <div className="flex items-center justify-between gap-2">
                <span className="text-label-md font-label-md text-on-surface truncate">{t(`stages.${row.node}.label`, { defaultValue: row.node })}</span>
                <span className="text-[11px] font-mono tabular-nums text-on-surface-variant/60 shrink-0">{formatMs(row.ms)}</span>
              </div>
              <p className="text-body-sm font-body-sm text-on-surface-variant leading-tight">
                {t(`stages.${row.node}.description`, { defaultValue: '' })}
              </p>
              <div className="mt-1 h-1.5 rounded-full bg-black/5 dark:bg-white/10 overflow-hidden">
                <div
                  className={`h-full rounded-full ${row.kind === 'llm' ? 'bg-tertiary' : 'bg-primary'}`}
                  style={{ width: `${widths[i]}%` }}
                />
              </div>
              <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[10px] uppercase tracking-wider">
                <span className={`px-1.5 py-0.5 rounded ${row.kind === 'llm' ? 'bg-tertiary/15 text-tertiary' : 'bg-primary/10 text-primary'}`}>
                  {row.kind === 'llm' ? t('trace.graph.llm') : t('trace.graph.rules')}
                </span>
                {row.llmCalls > 0 && <span className="text-on-surface-variant">{t('trace.graph.calls', { count: row.llmCalls })}</span>}
                {row.note && <span className="px-1.5 py-0.5 rounded bg-error/10 text-error">{row.note}</span>}
                {row.urgency && <span className="text-on-surface-variant">→ {t(`urgency.${row.urgency}`, { defaultValue: row.urgency })}</span>}
              </div>
            </div>
          </div>
        ))}
      </div>

      {chain && <Chain chain={chain} labels={labels} lang={lang} />}
    </div>
  )
}

function Summary({ chain }) {
  const { t } = useTranslation()
  return (
    <div className="rounded-xl bg-surface-container shadow-sm p-sm flex flex-col gap-xs" data-testid="trace-summary">
      <div className="flex items-center justify-between gap-2">
        {chain.urgency ? <UrgencyBadge level={chain.urgency} /> : <span />}
        <span className="text-[11px] font-mono tabular-nums text-on-surface-variant/70">
          {formatMs(chain.totalMs)} · {t('trace.graph.calls', { count: chain.llmCalls })}
        </span>
      </div>
      {chain.decidedBy && (
        <p className="text-body-sm font-body-sm text-on-surface-variant">
          {t('trace.graph.decidedBy')}: <strong className="text-on-surface">{t(`trace.graph.by.${chain.decidedBy}`, { defaultValue: chain.decidedBy })}</strong>
          {chain.floor && <> · {t('trace.graph.floor')}: <strong className="text-on-surface">{t(`urgency.${chain.floor}`, { defaultValue: chain.floor })}</strong></>}
        </p>
      )}
      {chain.unverified && (
        <p className="text-body-sm font-body-sm text-error flex items-center gap-1">
          <span className="material-symbols-outlined text-[16px]">report</span>{t('trace.graph.unverified')}
        </p>
      )}
    </div>
  )
}

function Chain({ chain, labels, lang }) {
  const { t } = useTranslation()
  const nameOf = (id) => {
    const n = labels.get(id)
    return (n && (lang === 'vi' ? n.label_vi : n.label_en)) || n?.label_en || stripId(id)
  }
  const columns = [
    { key: 'findings', title: t('trace.graph.chainFindings'), ids: chain.present, tone: 'bg-[#2a9bb0]/15 text-[#1f7a8b] dark:text-[#6fd0e0]' },
    { key: 'signs', title: t('trace.graph.chainSigns'), ids: chain.emergencySigns, tone: 'bg-error/10 text-error' },
    { key: 'rules', title: t('trace.graph.chainRules'), ids: chain.rules, tone: 'bg-[#8a63d2]/15 text-[#6b46b8] dark:text-[#c1a7f0]' },
    { key: 'cls', title: t('trace.graph.chainClassifications'), ids: chain.classifications, tone: 'bg-[#e08a2e]/15 text-[#a8631a] dark:text-[#f0b46b]' },
  ].filter((c) => c.ids.length > 0)

  if (columns.length === 0) return null
  return (
    <div className="flex flex-col gap-sm" data-testid="ontology-chain">
      <h4 className="text-[11px] font-bold uppercase tracking-widest text-on-surface-variant">{t('trace.graph.chain')}</h4>
      {columns.map((col, idx) => (
        <div key={col.key} className="flex flex-col gap-1">
          {idx > 0 && <span className="material-symbols-outlined text-[16px] text-on-surface-variant/40 self-center">south</span>}
          <span className="text-[10px] uppercase tracking-wider text-on-surface-variant/70">{col.title}</span>
          <div className="flex flex-wrap gap-1.5">
            {col.ids.map((id) => (
              <Link
                key={id}
                to={`/ontology?focus=${encodeURIComponent(id)}`}
                title={t('trace.graph.openInGraph')}
                className={`text-[12px] leading-snug px-2 py-1 rounded-lg hover:opacity-80 transition-opacity ${col.tone}`}
              >
                {nameOf(id)}
              </Link>
            ))}
          </div>
        </div>
      ))}
      {chain.unknownCount > 0 && (
        <p className="text-[11px] text-on-surface-variant/70">{t('trace.graph.unknownCount', { count: chain.unknownCount })}</p>
      )}
      {chain.medAlerts.length > 0 && (
        <p className="text-[11px] text-on-surface-variant/70">{t('trace.graph.medAlerts', { count: chain.medAlerts.length })}</p>
      )}
    </div>
  )
}
