import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import Rise from './Rise'
import UrgencyBadge from './UrgencyBadge'
import { barWidths, chainOf, formatMs, stripId, timelineRows } from './graphTrace'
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

const SECTION_TITLE = 'text-[15.5px] font-semibold leading-snug text-on-surface'

/** One finished step: a ring node on the line, who did it and how long it took, and what came out of it. */
export function StepRow({ row, width = 0, name, text, model = false, last = false, children }) {
  const { t } = useTranslation()
  const failed = Boolean(row?.note)
  const color = failed ? 'border-error text-error' : model ? 'border-tertiary text-tertiary' : 'border-primary text-primary'
  return (
    <Rise as="li" at={row?.at} delay={row?.delay} className="relative pb-5 pl-9 last:pb-1">
      {!last && <span className="absolute bottom-0 left-[10px] top-6 w-0.5 rounded-full bg-outline-variant" aria-hidden="true" />}
      <span className={`absolute left-0 top-0 flex size-[22px] items-center justify-center rounded-full border-2 bg-surface ${color}`} aria-hidden="true">
        <span className="material-symbols-outlined text-[13px]">{failed ? 'priority_high' : 'check'}</span>
      </span>
      <div className="flex items-center gap-2">
        <span className="min-w-0 text-label-md font-semibold text-on-surface">{name}</span>
        <span className={`shrink-0 rounded-full px-2 py-px text-[12px] leading-[18px] ${model ? 'bg-tertiary-container text-on-tertiary-container' : 'bg-primary-container text-on-primary-container'}`}>
          {model ? t('trace.graph.llm') : t('trace.graph.rules')}
        </span>
        <span className="ml-auto shrink-0 font-mono text-[12px] tabular text-on-surface-variant">{formatMs(row?.ms)}</span>
      </div>
      {text && <p className="mt-0.5 text-body-sm leading-snug text-on-surface-variant">{text}</p>}
      {failed && <p className="mt-0.5 text-body-sm leading-snug text-error">{row.note}</p>}
      {width > 0 && (
        <div className="mt-2 h-[3px] overflow-hidden rounded-full bg-surface-container-high" aria-hidden="true">
          <div className={`h-full rounded-full transition-[width] duration-700 ease-out ${model ? 'bg-tertiary' : 'bg-primary'}`} style={{ width: `${width}%` }} />
        </div>
      )}
      {children}
    </Rise>
  )
}

/**
 * The run in the order it happened: one row per finished agent, then the conclusion (urgency and why).
 * Used both while the agents work and afterwards, so nothing jumps when the answer arrives: rows only get added below.
 * `showWhy` adds the findings, rules and classifications behind the level.
 */
export default function GraphTrace({ trace, showWhy = true }) {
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
    <div className="flex flex-col gap-6">
      <ol data-testid="agent-timeline" aria-label={t('trace.graph.timeline')}>
        {rows.map((row, i) => (
          <StepRow
            key={`${row.node}-${i}`}
            row={row}
            width={widths[i]}
            name={t(`stages.${row.node}.label`, { defaultValue: row.node })}
            text={resultText(row, t, nameOf) ?? t(`stages.${row.node}.description`, { defaultValue: '' })}
            model={row.kind === 'llm'}
            last={i === rows.length - 1}
          />
        ))}
      </ol>

      {chain && (
        <Rise at={live?.endedAt} delay={live?.endDelay} className="flex flex-col gap-6">
          <Summary chain={chain} waiting={waiting} totals={turnTotals(trace)} />
          {showWhy && <Chain chain={chain} nameOf={nameOf} />}
        </Rise>
      )}
    </div>
  )
}

function Summary({ chain, waiting, totals }) {
  const { t } = useTranslation()
  const facts = [
    chain.decidedBy && [t('trace.graph.decidedBy'), t(`trace.graph.by.${chain.decidedBy}`, { defaultValue: chain.decidedBy })],
    chain.floor && [t('trace.graph.floor'), t(`urgency.${chain.floor}`, { defaultValue: chain.floor })],
    totals.ms != null && [t('trace.graph.time'), formatMs(totals.ms)],
    [t('trace.graph.modelCalls'), totals.calls],
  ].filter(Boolean)
  return (
    <div className="flex flex-col items-start gap-3 rounded-2xl bg-surface-container-low p-4" data-testid="trace-summary">
      {chain.urgency
        ? <UrgencyBadge level={chain.urgency} />
        : <span className="text-label-md text-on-surface">{waiting ? t('trace.graph.awaiting') : t('trace.graph.working')}</span>}
      <dl className="grid w-full grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 text-body-sm">
        {facts.map(([name, value]) => (
          <div key={name} className="contents">
            <dt className="text-on-surface-variant">{name}</dt>
            <dd className="text-right font-medium text-on-surface first-letter:uppercase">{value}</dd>
          </div>
        ))}
      </dl>
      {chain.unverified && (
        <p className="flex items-start gap-1.5 text-body-sm text-error">
          <span className="material-symbols-outlined mt-0.5 text-[16px]" aria-hidden="true">report</span>{t('trace.graph.unverified')}
        </p>
      )}
    </div>
  )
}

function Chain({ chain, nameOf }) {
  const { t } = useTranslation()
  const groups = [
    { key: 'findings', title: t('trace.graph.chainFindings'), ids: chain.present, dot: 'bg-primary' },
    { key: 'signs', title: t('trace.graph.chainSigns'), ids: chain.emergencySigns, dot: 'bg-emergency' },
    { key: 'rules', title: t('trace.graph.chainRules'), ids: chain.rules, dot: 'bg-tertiary' },
    { key: 'cls', title: t('trace.graph.chainClassifications'), ids: chain.classifications, dot: 'bg-soon' },
  ].filter((c) => c.ids.length > 0)

  if (groups.length === 0) return null
  return (
    <div className="flex flex-col gap-4" data-testid="ontology-chain">
      <h4 className={SECTION_TITLE}>{t('trace.graph.chain')}</h4>
      {groups.map((group) => (
        <section key={group.key} className="flex flex-col gap-2">
          <h5 className="flex items-center gap-2 text-label-sm font-normal text-on-surface-variant">
            <span className={`size-2 rounded-full ${group.dot}`} aria-hidden="true" />{group.title}
          </h5>
          <ul className="flex flex-wrap gap-1.5">
            {group.ids.map((id) => (
              <li key={id} className="max-w-full">
                <Link
                  to={`/ontology?focus=${encodeURIComponent(id)}`}
                  title={t('trace.graph.openInGraph')}
                  className="inline-flex max-w-full items-center gap-1 rounded-2xl border border-outline-variant bg-surface py-1.5 pl-3 pr-2 text-body-sm leading-snug text-on-surface transition-colors hover:border-primary hover:bg-accent-wash focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
                >
                  <span className="min-w-0 first-letter:uppercase">{nameOf(id)}</span>
                  <span className="material-symbols-outlined shrink-0 text-[15px] text-on-surface-variant" aria-hidden="true">north_east</span>
                </Link>
              </li>
            ))}
          </ul>
        </section>
      ))}
      {(chain.unknownCount > 0 || chain.medAlerts.length > 0) && (
        <p className="text-label-sm font-normal leading-5 text-on-surface-variant">
          {chain.unknownCount > 0 && t('trace.graph.unknownCount', { count: chain.unknownCount })}{' '}
          {chain.medAlerts.length > 0 && t('trace.graph.medAlerts', { count: chain.medAlerts.length })}
        </p>
      )}
    </div>
  )
}
