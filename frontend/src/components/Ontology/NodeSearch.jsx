import { useId, useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { search } from './graphModel'
import { cssColorOf, useNodeName } from './nodeName'

/** Search box over the graph. Works with the keyboard: arrows move through the hits, Enter opens one, Escape clears. */
export default function NodeSearch({ index, onChoose }) {
  const { t } = useTranslation()
  const nameOf = useNodeName()
  const listId = useId()
  const [query, setQuery] = useState('')
  const [active, setActive] = useState(0)
  const hits = useMemo(() => search(index, query), [index, query])
  const open = query.trim() !== ''

  const type = (text) => { setQuery(text); setActive(0) }
  const choose = (node) => { type(''); onChoose(node.id) }
  const onKeyDown = (e) => {
    if (e.key === 'Escape') type('')
    if (!hits.length || e.nativeEvent.isComposing) return
    if (e.key === 'Enter') choose(hits[active])
    const step = { ArrowDown: 1, ArrowUp: -1 }[e.key]
    if (step) {
      e.preventDefault()
      setActive((active + step + hits.length) % hits.length)
    }
  }

  return (
    <div className="relative min-w-0 flex-1 sm:max-w-[340px]">
      <span className="material-symbols-outlined pointer-events-none absolute left-4 top-[11px] text-[20px] text-on-surface-variant" aria-hidden="true">search</span>
      <input
        type="text"
        role="combobox"
        aria-expanded={open}
        aria-controls={listId}
        aria-activedescendant={open && hits.length ? `${listId}-${active}` : undefined}
        aria-label={t('ontology.search')}
        placeholder={t('ontology.search')}
        autoComplete="off"
        value={query}
        onChange={(e) => type(e.target.value)}
        onKeyDown={onKeyDown}
        className="h-[42px] w-full truncate rounded-full border border-outline-soft bg-surface pl-11 pr-4 text-body-sm text-on-surface shadow-soft placeholder:text-on-surface-variant focus:border-primary focus:ring-0 focus-visible:shadow-ring"
      />
      {open && (
        <ul id={listId} role="listbox" aria-label={t('ontology.search')} className="scroll-thin absolute left-0 right-0 top-full z-10 mt-2 max-h-80 overflow-y-auto rounded-2xl border border-outline-variant bg-surface p-1.5 shadow-soft-lg sm:w-[380px]">
          {hits.map((node, i) => (
            <li key={node.id} id={`${listId}-${i}`} role="option" aria-selected={i === active}>
              <button
                type="button"
                tabIndex={-1}
                onClick={() => choose(node)}
                onPointerMove={() => setActive(i)}
                className={`flex w-full items-start gap-2.5 rounded-xl px-3 py-2 text-left text-body-sm ${i === active ? 'bg-surface-container' : ''}`}
              >
                <span className="mt-[7px] size-2 shrink-0 rounded-full" style={{ background: cssColorOf(node) }} aria-hidden="true" />
                <span className="min-w-0 flex-1 text-on-surface first-letter:uppercase">{nameOf(node)}</span>
                <span className="mt-0.5 shrink-0 text-label-sm font-normal text-on-surface-variant">{t(`ontology.type.${node.type}`, node.type)}</span>
              </button>
            </li>
          ))}
          {hits.length === 0 && <li className="px-3 py-2 text-body-sm text-on-surface-variant">{t('ontology.noHits', { query: query.trim() })}</li>}
        </ul>
      )}
    </div>
  )
}
