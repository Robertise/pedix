import { useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import UrgencyBadge from '../Chat/UrgencyBadge'
import { URGENCY_LEVELS } from '../Chat/urgency'
import { assessmentGroupsOf, groupsOf, labelOf, levelIdOf } from './graphModel'
import { cssColorOf, useNodeName } from './nodeName'

const FOCUS = 'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary'
const CHIP = `inline-flex max-w-full items-center gap-2 rounded-2xl border border-outline-variant bg-surface px-3 py-1.5 text-left text-body-sm leading-snug text-on-surface transition-colors hover:border-primary hover:bg-accent-wash ${FOCUS}`
const SHOWN_AT_FIRST = 3
const OPEN_AT_FIRST = 2
const SHOWN_AS_CHIPS = ['appliesToAge.out', 'emergencyFor.out', 'thresholdAge.out', 'contraindicatedFor.out', 'subClassOf.in', 'subClassOf.out', 'inGroup.out', 'entryAny.in']
const GROUP_ICON = {
  requires: 'rule', excludes: 'block', concludes: 'flag', hasUrgency: 'speed', entryAny: 'playlist_add_check', inGroup: 'folder',
  subClassOf: 'account_tree', emergencyFor: 'emergency', thresholdAge: 'straighten', recommends: 'task_alt', avoidWith: 'do_not_disturb_on',
  contraindicatedFor: 'do_not_disturb_on', appliesToAge: 'child_care', supportedBy: 'menu_book',
}
const START_CONCEPTS = ['PO:fd_fever', 'PO:fd_fast_breathing', 'PO:fd_diarrhoea', 'PO:ds_convulsions', 'PO:med_aspirin']

/** One connection: its name, and below it only what helps to choose (the care level it leads to, how it is needed, the page). */
function Row({ index, row, ambiguous, showLevel, onChoose }) {
  const { t } = useTranslation()
  const nameOf = useNodeName()
  const node = index.nodes.get(row.to)
  const levelId = showLevel && node.type !== 'UrgencyLevel' ? levelIdOf(index, row.to) : null
  const need = row.rel.startsWith('requires') && t(`ontology.rel.${row.rel}`, { count: row.n })
  const where = ambiguous && assessmentGroupsOf(index, row.to).map((id) => nameOf(index.nodes.get(id))).join(', ')
  const pages = row.pages.length > 0 && (/^\d/.test(row.pages[0])
    ? t('ontology.page', { pages: row.pages.join(', ') })
    : row.pages.join(', '))
  return (
    <li>
      <button
        type="button"
        onClick={() => onChoose(row.to)}
        className={`flex w-full items-start gap-2.5 rounded-2xl border border-outline-variant bg-surface px-3.5 py-2.5 text-left transition-colors hover:border-primary hover:bg-accent-wash ${FOCUS}`}
      >
        <span className="mt-[7px] size-2 shrink-0 rounded-full" style={{ background: cssColorOf(node) }} aria-hidden="true" />
        <span className="min-w-0 flex-1">
          <span className="block text-body-sm text-on-surface first-letter:uppercase">{nameOf(node)}</span>
          {(levelId || need || where || pages) && (
            <span className="mt-1.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-label-sm font-normal text-on-surface-variant">
              {levelId && <UrgencyBadge level={index.nodes.get(levelId).value} size="sm" />}
              {need && <span>{need}</span>}
              {where && <span>{where}</span>}
              {pages && <span>{pages}</span>}
            </span>
          )}
        </span>
      </button>
    </li>
  )
}

/** A folding group of connections. Long ones start with a few rows. */
function Group({ index, group, openAtFirst, onChoose }) {
  const { t } = useTranslation()
  const nameOf = useNodeName()
  const [open, setOpen] = useState(openAtFirst)
  const [all, setAll] = useState(false)
  const names = group.rows.map((row) => nameOf(index.nodes.get(row.to)))
  const chips = SHOWN_AS_CHIPS.includes(group.key)
  const rows = chips || all ? group.rows : group.rows.slice(0, SHOWN_AT_FIRST)
  return (
    <section className="border-b border-outline-variant">
      <h3 className="[font-family:var(--font-body)]">
        <button
          type="button"
          onClick={() => setOpen(!open)}
          aria-expanded={open}
          className="flex min-h-[54px] w-full items-center gap-2.5 px-5 py-2 text-left text-[15px] font-semibold leading-snug text-on-surface transition-colors hover:bg-surface-container-low focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-primary md:px-6"
        >
          <span className="material-symbols-outlined shrink-0 text-[20px] text-on-surface-variant" aria-hidden="true">{GROUP_ICON[group.rel] || 'link'}</span>
          <span className="min-w-0">{t(`ontology.group.${group.key}`, { defaultValue: t(`ontology.rel.${group.rel}`, group.rel) })}</span>
          <span className="shrink-0 rounded-full bg-surface-container px-2.5 py-0.5 text-label-sm font-normal tabular text-on-surface-variant">{group.rows.length}</span>
          <span className={`material-symbols-outlined ml-auto shrink-0 text-[20px] text-on-surface-variant transition-transform duration-200 ${open ? 'rotate-180' : ''}`} aria-hidden="true">expand_more</span>
        </button>
      </h3>
      {open && (
        <div className="flex flex-col items-start gap-2 px-5 pb-5 md:px-6">
          {chips ? (
            <ul className="flex flex-wrap gap-1.5">
              {rows.map((row) => {
                const node = index.nodes.get(row.to)
                return (
                  <li key={row.to} className="max-w-full">
                    <button type="button" onClick={() => onChoose(row.to)} className={CHIP}>
                      <span className="size-2 shrink-0 rounded-full" style={{ background: cssColorOf(node) }} aria-hidden="true" />
                      <span className="min-w-0 first-letter:uppercase">{nameOf(node)}</span>
                    </button>
                  </li>
                )
              })}
            </ul>
          ) : (
            <ul className="flex w-full flex-col gap-2">
              {rows.map((row, i) => (
                <Row key={`${row.to}-${row.rel}`} index={index} row={row} ambiguous={names.indexOf(names[i]) !== names.lastIndexOf(names[i])} showLevel={group.rel !== 'hasUrgency'} onChoose={onChoose} />
              ))}
            </ul>
          )}
          {!chips && group.rows.length > SHOWN_AT_FIRST && (
            <button type="button" onClick={() => setAll(!all)} className={`-ml-1 rounded-full px-3 py-1.5 text-label-md text-primary transition-colors hover:bg-primary-container ${FOCUS}`}>
              {all ? t('ontology.showLess') : t('ontology.showAll', { total: group.rows.length })}
            </button>
          )}
        </div>
      )}
    </section>
  )
}

/** Everything about the selected node. Give it `key={node.id}`, so another node starts with its own groups open. */
export function NodeDetails({ index, node, hiddenCount, onChoose, onClose }) {
  const { t, i18n } = useTranslation()
  const nameOf = useNodeName()
  const groups = useMemo(() => groupsOf(index, node.id), [index, node])
  const levelId = levelIdOf(index, node.id)
  const other = labelOf(node, i18n.language === 'vi' ? 'en' : 'vi')
  const name = nameOf(node)
  const facts = [
    [t('ontology.fact.connections'), groups.reduce((n, g) => n + g.rows.length, 0)],
    node.observability && [t('ontology.fact.observability'), t(`ontology.obs.${node.observability}`, node.observability)],
    node.generalDangerSign && [t('ontology.fact.gds'), t('ontology.fact.gdsValue')],
    node.color && [t('ontology.fact.color'), t(`ontology.color.${node.color}`, node.color)],
    node.type === 'AgeGroup' && node.min_days !== undefined
      && [t('ontology.fact.days'), t('ontology.fact.daysValue', { from: node.min_days, to: node.max_days })],
  ].filter(Boolean)

  return (
    <>
      <header className="flex flex-col items-start gap-3 border-b border-outline-variant px-5 pb-5 pt-5 md:px-6">
        <div className="flex w-full items-center gap-2">
          <span
            className="inline-flex items-center gap-2 rounded-full py-1 pl-2.5 pr-3 text-label-sm text-on-surface"
            style={{ background: `color-mix(in oklab, ${cssColorOf(node)} 16%, var(--color-surface))` }}
          >
            <span className="size-2 rounded-full" style={{ background: cssColorOf(node) }} aria-hidden="true" />
            {t(`ontology.type.${node.type}`, node.type)}
          </span>
          <button type="button" onClick={onClose} aria-label={t('ontology.close')} title={t('ontology.close')} className={`-mr-2 ml-auto flex size-9 items-center justify-center rounded-full text-on-surface-variant transition-colors hover:bg-surface-container hover:text-on-surface ${FOCUS}`}>
            <span className="material-symbols-outlined text-[20px]" aria-hidden="true">close</span>
          </button>
        </div>
        <div>
          <h2 className={`font-semibold text-on-surface first-letter:uppercase ${name.length > 60 ? 'text-[19px] leading-snug' : 'text-[26px] leading-tight'}`}>{name}</h2>
          {other !== name && <p className="mt-1 text-body-sm text-on-surface-variant first-letter:uppercase">{other}</p>}
        </div>
        {levelId && levelId !== node.id && (
          <button type="button" onClick={() => onChoose(levelId)} className={`rounded-full transition-[filter] hover:brightness-95 dark:hover:brightness-125 ${FOCUS}`}>
            <UrgencyBadge level={index.nodes.get(levelId).value} />
          </button>
        )}
        <dl className="grid w-full grid-cols-2 gap-2">
          {facts.map(([term, value]) => (
            <div key={term} className="rounded-2xl bg-surface-container-low px-3.5 py-2.5">
              <dt className="text-[12.5px] leading-snug text-on-surface-variant">{term}</dt>
              <dd className="mt-0.5 text-body-sm font-medium text-on-surface">{value}</dd>
            </div>
          ))}
        </dl>
        {hiddenCount > 0 && (
          <button type="button" onClick={() => onChoose(node.id)} className={`inline-flex min-h-10 items-center gap-2 rounded-full bg-primary-container px-4 py-2 text-label-md text-on-primary-container transition-[filter] hover:brightness-95 dark:hover:brightness-110 ${FOCUS}`}>
            <span className="material-symbols-outlined text-[18px]" aria-hidden="true">hub</span>
            {t('ontology.showMore', { count: hiddenCount })}
          </button>
        )}
      </header>
      {groups.map((group, i) => <Group key={group.key} index={index} group={group} openAtFirst={i < OPEN_AT_FIRST} onChoose={onChoose} />)}
      <p className="px-5 py-5 text-label-sm font-normal text-on-surface-variant md:px-6">
        {t('ontology.id')} <code className="break-all font-mono text-[12px] text-on-surface">{node.id}</code>
      </p>
    </>
  )
}

/** Shown while nothing is selected: what the graph is, places to start from, and how to move around. */
export function GraphIntro({ index, onChoose }) {
  const { t, i18n } = useTranslation()
  const nameOf = useNodeName()
  const nodes = [...index.nodes.values()].filter((n) => n.type !== 'ColorMapping')
  const links = index.links.filter((l) => index.nodes.get(l.source).type !== 'ColorMapping' && index.nodes.get(l.target).type !== 'ColorMapping')
  const levels = [...URGENCY_LEVELS].reverse().map((value) => nodes.find((n) => n.type === 'UrgencyLevel' && n.value === value)).filter(Boolean)
  const starts = START_CONCEPTS.map((id) => index.nodes.get(id)).filter(Boolean)
  const heading = 'text-[15.5px] font-semibold leading-snug text-on-surface'
  return (
    <div className="flex flex-col gap-7 px-5 py-6 md:px-6">
      <div>
        <h2 className="text-[26px] font-semibold leading-tight text-on-surface">{t('ontology.title')}</h2>
        <p className="mt-2 text-body-sm text-on-surface-variant">{t('ontology.intro.lead')}</p>
        <dl className="mt-4 grid grid-cols-2 gap-2">
          {[[nodes.length, 'concepts'], [links.length, 'links']].map(([n, key]) => (
            <div key={key} className="flex flex-col-reverse rounded-2xl bg-surface-container-low px-4 py-3">
              <dt className="text-label-sm font-normal text-on-surface-variant">{t(`ontology.intro.${key}`)}</dt>
              <dd className="font-headline-sm text-[24px] font-semibold leading-tight tabular text-on-surface">{n.toLocaleString(i18n.language)}</dd>
            </div>
          ))}
        </dl>
      </div>
      <section className="flex flex-col gap-3">
        <h3 className={heading}>{t('ontology.intro.start')}</h3>
        <div className="flex flex-wrap gap-1.5">
          {starts.map((node) => (
            <button key={node.id} type="button" onClick={() => onChoose(node.id)} className={CHIP}>
              <span className="size-2 shrink-0 rounded-full" style={{ background: cssColorOf(node) }} aria-hidden="true" />
              <span className="min-w-0 first-letter:uppercase">{nameOf(node)}</span>
            </button>
          ))}
        </div>
      </section>
      <section className="flex flex-col gap-3">
        <h3 className={heading}>{t('ontology.intro.levels')}</h3>
        <div className="flex flex-wrap gap-1.5">
          {levels.map((node) => (
            <button key={node.id} type="button" onClick={() => onChoose(node.id)} className={`rounded-full transition-[filter] hover:brightness-95 dark:hover:brightness-125 ${FOCUS}`}>
              <UrgencyBadge level={node.value} />
            </button>
          ))}
        </div>
      </section>
      <section className="flex flex-col gap-3">
        <h3 className={heading}>{t('ontology.intro.how')}</h3>
        <ul className="flex flex-col gap-2.5 text-body-sm text-on-surface-variant">
          {[['touch_app', 'open'], ['pan_tool_alt', 'move'], ['menu_book', 'source']].map(([icon, key]) => (
            <li key={key} className="flex items-start gap-2.5">
              <span className="material-symbols-outlined shrink-0 text-[20px] text-primary" aria-hidden="true">{icon}</span>{t(`ontology.intro.${key}`)}
            </li>
          ))}
        </ul>
      </section>
    </div>
  )
}
