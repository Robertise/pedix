import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import Rise from './Rise'
import UrgencyBadge from './UrgencyBadge'
import {
  GRAPH_NODE_ICONS, barWidths, chainOf, formatMs, stripId, timelineRows,
} from './graphTrace'
import { resultText, turnTotals } from './liveTrace'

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

const SECTION_TITLE = 'text-label-md font-semibold text-on-surface'

/**
 * The run in the order it happened: one row per finished agent, then the conclusion (urgency and why).
 * Used both while the agents work and afterwards, so nothing jumps when the answer arrives: rows only get added below.
 */
export default function GraphTrace({ trace }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language === 'vi' ? 'vi' : 'en'
  const labels = useOntologyLabels()
  const rows = timelineRows(trace)
  const widths = barWidths(rows)
  const chain = chainOf(trace)
  const waiting = !chain?.urgency && rows.at(-1)?.node === 'ask_parent'
  const live = trace.live
  const nameOf = (id) => {
    const n = labels.get(id)
    return (n && (lang === 'vi' ? n.label_vi : n.label_en)) || n?.label_en || stripId(id)
  }

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-col gap-3" data-testid="agent-timeline">
        <h4 className={SECTION_TITLE}>{t('trace.graph.timeline')}</h4>
        <ol className="flex flex-col gap-3.5">
          {rows.map((row, i) => (
            <Rise as="li" key={`${row.node}-${i}`} at={row.at} delay={row.delay} className="flex gap-3 items-start">
              <div className="w-8 h-8 rounded-full bg-surface border border-outline-variant flex items-center justify-center shrink-0">
                <span className={`material-symbols-outlined text-[16px] ${row.kind === 'llm' ? 'text-tertiary' : 'text-primary'}`} aria-hidden="true">{GRAPH_NODE_ICONS[row.node] || 'circle'}</span>
              </div>
              <div className="flex-1 min-w-0">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-label-md text-on-surface truncate">{t(`stages.${row.node}.label`, { defaultValue: row.node })}</span>
                  <span className="text-label-sm font-mono tabular text-on-surface-variant shrink-0">{formatMs(row.ms)}</span>
                </div>
                <p className="text-body-sm text-on-surface-variant leading-snug">
                  {resultText(row, t, nameOf) ?? t(`stages.${row.node}.description`, { defaultValue: '' })}
                </p>
                <div className="mt-1.5 h-1 rounded-full bg-surface-container-high overflow-hidden">
                  <div
                    className={`h-full rounded-full transition-[width] duration-500 ease-out ${row.kind === 'llm' ? 'bg-tertiary' : 'bg-primary'}`}
                    style={{ width: `${widths[i]}%` }}
                  />
                </div>
                <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-label-sm">
                  <span className={`px-1.5 py-0.5 rounded-md ${row.kind === 'llm' ? 'bg-tertiary-container text-on-tertiary-container' : 'bg-primary-container text-on-primary-container'}`}>
                    {row.kind === 'llm' ? t('trace.graph.llm') : t('trace.graph.rules')}
                  </span>
                  {row.llmCalls > 0 && <span className="text-on-surface-variant">{t('trace.graph.calls', { count: row.llmCalls })}</span>}
                  {row.note && <span className="px-1.5 py-0.5 rounded-md bg-error-container text-on-error-container">{row.note}</span>}
                </div>
              </div>
            </Rise>
          ))}
        </ol>
      </div>

      {chain && (
        <Rise at={live?.endedAt} delay={live?.endDelay} className="flex flex-col gap-5">
          <Summary chain={chain} waiting={waiting} totals={turnTotals(trace)} />
          <Chain chain={chain} nameOf={nameOf} />
        </Rise>
      )}
    </div>
  )
}

function Summary({ chain, waiting, totals }) {
  const { t } = useTranslation()
  return (
    <div className="rounded-xl bg-surface border border-outline-variant p-3 flex flex-col gap-2" data-testid="trace-summary">
      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 min-h-[28px]">
        {chain.urgency
          ? <UrgencyBadge level={chain.urgency} />
          : <span className="text-label-md text-on-surface-variant">{waiting ? t('trace.graph.awaiting') : t('trace.graph.working')}</span>}
        <span className="text-label-sm font-normal tabular text-on-surface-variant">
          {formatMs(totals.ms)}{totals.ms != null && ', '}{t('trace.graph.calls', { count: totals.calls })}
        </span>
      </div>
      {chain.decidedBy && (
        <p className="text-body-sm text-on-surface-variant">
          {t('trace.graph.decidedBy')}: <strong className="font-semibold text-on-surface">{t(`trace.graph.by.${chain.decidedBy}`, { defaultValue: chain.decidedBy })}</strong>
          {chain.floor && <><br />{t('trace.graph.floor')}: <strong className="font-semibold text-on-surface">{t(`urgency.${chain.floor}`, { defaultValue: chain.floor })}</strong></>}
        </p>
      )}
      {chain.unverified && (
        <p className="text-body-sm text-error flex items-start gap-1.5">
          <span className="material-symbols-outlined text-[16px] mt-0.5" aria-hidden="true">report</span>{t('trace.graph.unverified')}
        </p>
      )}
    </div>
  )
}

function Chain({ chain, nameOf }) {
  const { t } = useTranslation()
  const columns = [
    { key: 'findings', title: t('trace.graph.chainFindings'), ids: chain.present, tone: 'bg-primary-container text-on-primary-container' },
    { key: 'signs', title: t('trace.graph.chainSigns'), ids: chain.emergencySigns, tone: 'bg-error-container text-on-error-container' },
    { key: 'rules', title: t('trace.graph.chainRules'), ids: chain.rules, tone: 'bg-tertiary-container text-on-tertiary-container' },
    { key: 'cls', title: t('trace.graph.chainClassifications'), ids: chain.classifications, tone: 'bg-soon-container text-soon' },
  ].filter((c) => c.ids.length > 0)

  if (columns.length === 0) return null
  return (
    <div className="flex flex-col gap-2.5" data-testid="ontology-chain">
      <h4 className={SECTION_TITLE}>{t('trace.graph.chain')}</h4>
      <ol className="flex flex-col gap-3 border-l border-outline-variant ml-1.5 pl-4">
        {columns.map((col) => (
          <li key={col.key} className="flex flex-col gap-1.5 relative">
            <span className="absolute -left-[21px] top-[7px] w-2.5 h-2.5 rounded-full bg-surface border-2 border-primary" aria-hidden="true" />
            <span className="text-label-sm text-on-surface-variant">{col.title}</span>
            <div className="flex flex-wrap gap-1.5">
              {col.ids.map((id) => (
                <Link
                  key={id}
                  to={`/ontology?focus=${encodeURIComponent(id)}`}
                  title={t('trace.graph.openInGraph')}
                  className={`text-body-sm leading-snug px-2.5 py-1 rounded-lg hover:brightness-95 transition-[filter] ${col.tone}`}
                >
                  {nameOf(id)}
                </Link>
              ))}
            </div>
          </li>
        ))}
      </ol>
      {chain.unknownCount > 0 && (
        <p className="text-label-sm text-on-surface-variant">{t('trace.graph.unknownCount', { count: chain.unknownCount })}</p>
      )}
      {chain.medAlerts.length > 0 && (
        <p className="text-label-sm text-on-surface-variant">{t('trace.graph.medAlerts', { count: chain.medAlerts.length })}</p>
      )}
    </div>
  )
}
