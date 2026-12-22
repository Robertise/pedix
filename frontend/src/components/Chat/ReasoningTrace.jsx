import { useState, useRef, useCallback, useEffect } from 'react'
import { useTranslation } from 'react-i18next'
import GraphTrace, { StepRow } from './GraphTrace.jsx'
import StatusRing from './StatusRing'
import { isGraphTrace, formatMs } from './graphTrace'
import { currentStage, turnTotals } from './liveTrace'

// The legacy pipeline's stages, in order. Labels and descriptions come from the i18n catalog: stages.<key>
const LEGACY_STAGES = ['stage0', 'content_check', 'intent', 'stage1', 'stage2', 'stage3', 'openfda_lookup', 'stage4']
const LEGACY_MODEL_STAGES = ['intent', 'stage1', 'stage3']
const PANEL_BTN = 'flex size-9 shrink-0 items-center justify-center rounded-full text-on-surface-variant transition-colors hover:bg-surface-container hover:text-on-surface focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary'

const MIN_WIDTH = 300
const MAX_WIDTH = 600
const DEFAULT_WIDTH = 380
const NEAR_BOTTOM_PX = 48

/**
 * Keeps the newest step in view while the run grows, like a chat log. Scrolling up stops it (the reader is reading),
 * scrolling back to the bottom resumes it. Opening the trace of an earlier message starts at its top.
 */
function useFollowNewest(live) {
  const ref = useRef(null)
  const following = useRef(true)
  const startedAt = live?.startedAt
  const endedAt = live?.endedAt
  const count = live?.rows.length ?? 0

  useEffect(() => {
    following.current = !endedAt
    if (ref.current) ref.current.scrollTop = 0
    // only when another run is shown, not when this one ends
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [startedAt])

  useEffect(() => {
    if (!following.current || !count) return
    const el = ref.current
    const calm = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
    el?.scrollTo?.({ top: el.scrollHeight, behavior: calm ? 'auto' : 'smooth' })
  }, [startedAt, count, endedAt])

  return {
    ref,
    onWheel: (e) => { if (e.deltaY < 0) following.current = false },
    onTouchMove: () => { following.current = false },
    onScroll: (e) => {
      const el = e.currentTarget
      if (el.scrollHeight - el.scrollTop - el.clientHeight < NEAR_BOTTOM_PX) following.current = true
    },
  }
}

/**
 * ReasoningTrace panel: what each agent did, and why the answer landed on its level.
 *
 * Props:
 *   trace        reasoning trace of the selected answer, or the live one while it is being made (or null)
 *   isStreaming  whether the agents are still working
 *   isOpen       whether the panel is expanded or collapsed
 *   onToggle     callback to toggle open/closed (controlled by ChatPage)
 *   width        controlled width in px
 *   onWidthChange callback(newWidth) from drag-to-resize
 *   isSheet      shown over the chat on smaller screens: fills its container and closes instead of collapsing
 */
export default function ReasoningTrace({ trace, isStreaming, isOpen, onToggle, width, onWidthChange, isSheet = false }) {
  const { t } = useTranslation()
  const dragStartX = useRef(null)
  const dragStartWidth = useRef(null)
  const scrollProps = useFollowNewest(trace?.live)
  const stage = currentStage(trace?.live)

  const handleDragMouseDown = useCallback((e) => {
    e.preventDefault()
    dragStartX.current = e.clientX
    dragStartWidth.current = width

    const onMouseMove = (moveEvent) => {
      // Dragging the left handle leftward increases width (the panel is on the right)
      const delta = dragStartX.current - moveEvent.clientX
      const newWidth = Math.min(MAX_WIDTH, Math.max(MIN_WIDTH, (dragStartWidth.current || DEFAULT_WIDTH) + delta))
      onWidthChange?.(newWidth)
    }
    const onMouseUp = () => {
      document.removeEventListener('mousemove', onMouseMove)
      document.removeEventListener('mouseup', onMouseUp)
    }
    document.addEventListener('mousemove', onMouseMove)
    document.addEventListener('mouseup', onMouseUp)
  }, [width, onWidthChange])

  const { ms } = turnTotals(trace)

  if (!isOpen) {
    return (
      <aside className="flex h-full shrink-0 flex-col items-center gap-3 border-l border-outline-variant bg-surface py-3" style={{ width: 48 }}>
        <button type="button" onClick={onToggle} title={t('trace.show')} aria-label={t('trace.show')} className={PANEL_BTN}>
          <span className="material-symbols-outlined text-[20px]" aria-hidden="true">left_panel_open</span>
        </button>
        <span
          className="select-none text-label-sm text-on-surface-variant"
          style={{ writingMode: 'vertical-rl', textOrientation: 'mixed', transform: 'rotate(180deg)' }}
        >
          {t('trace.vertical')}
        </span>
      </aside>
    )
  }

  const status = isStreaming
    ? (stage ? t(`stages.${stage}.running`, { defaultValue: t('stages.graphThinking') }) : t('stages.graphThinking'))
    : trace?.graph
      ? t(`trace.graph.variants.${trace.graph.variant}`, { defaultValue: trace.graph.variant })
      : null

  return (
    <aside
      className={`relative flex h-full shrink-0 flex-col bg-surface ${isSheet ? 'w-full' : 'border-l border-outline-variant'}`}
      style={isSheet ? undefined : { width }}
      aria-label={t('trace.title')}
    >
      {!isSheet && (
        <div
          onMouseDown={handleDragMouseDown}
          className="absolute bottom-0 left-0 top-0 z-20 -ml-[3px] w-1.5 cursor-col-resize transition-colors hover:bg-primary-fixed"
          title={t('trace.resize')}
        />
      )}

      <div className="flex h-16 shrink-0 items-center gap-2 border-b border-outline-variant pl-5 pr-3">
        <div className="min-w-0 flex-1">
          <h3 className="truncate text-[16px] font-semibold leading-snug text-on-surface">{t('trace.title')}</h3>
          {status && (
            <p className="flex items-center gap-1.5 text-label-sm font-normal text-on-surface-variant">
              {isStreaming && <span className="material-symbols-outlined shrink-0 animate-spin text-[14px] text-primary" aria-hidden="true">progress_activity</span>}
              <span className="truncate first-letter:uppercase">{status}</span>
            </p>
          )}
        </div>
        {!isStreaming && ms != null && <span className="shrink-0 font-mono text-[12.5px] tabular text-on-surface-variant">{formatMs(ms)}</span>}
        <button
          type="button"
          onClick={onToggle}
          title={isSheet ? t('trace.close') : t('trace.collapse')}
          aria-label={isSheet ? t('trace.close') : t('trace.collapse')}
          className={PANEL_BTN}
        >
          <span className="material-symbols-outlined text-[20px]" aria-hidden="true">{isSheet ? 'close' : 'left_panel_close'}</span>
        </button>
      </div>

      <div {...scrollProps} className="scroll-thin flex-1 overflow-y-auto p-5">
        {isStreaming && !trace?.live?.rows.length ? null /* empty until the first agent is done */ : !trace ? (
          <div className="mt-14 flex flex-col items-center gap-4 text-center text-on-surface-variant">
            <StatusRing size={56} />
            <p className="max-w-[28ch] text-body-sm">{t('trace.empty')}</p>
          </div>
        ) : isGraphTrace(trace) ? (
          <GraphTrace trace={trace} />
        ) : (
          <ol>
            {LEGACY_STAGES.filter((key) => trace[key]).map((key, index, all) => (
              <LegacyStage
                key={key}
                name={key}
                data={trace[key]}
                row={{ ms: trace.latencies?.[key], ...trace.live?.rows.find((r) => r.node === key) }}
                last={index === all.length - 1}
              />
            ))}
          </ol>
        )}
      </div>
    </aside>
  )
}

/** A stage of the legacy pipeline: the same row, plus its raw result on request. */
function LegacyStage({ name, data, row, last }) {
  const { t } = useTranslation()
  const [open, setOpen] = useState(false)
  return (
    <StepRow
      row={row}
      name={t(`stages.${name}.label`)}
      text={t(`stages.${name}.description`)}
      model={LEGACY_MODEL_STAGES.includes(name)}
      last={last}
    >
      <button
        type="button"
        onClick={() => setOpen(!open)}
        aria-expanded={open}
        className="-ml-2 mt-1 rounded-full px-2 py-1 text-label-sm text-primary transition-colors hover:bg-primary-container focus-visible:outline-2 focus-visible:outline-primary"
      >
        {open ? t('trace.hide') : t('trace.view')}
      </button>
      {open && (
        <pre className="mt-1 max-h-[250px] overflow-auto whitespace-pre-wrap break-words rounded-xl bg-surface-container-low p-3 font-mono text-[12px] text-on-surface-variant">
          {JSON.stringify(data, null, 2)}
        </pre>
      )}
    </StepRow>
  )
}
