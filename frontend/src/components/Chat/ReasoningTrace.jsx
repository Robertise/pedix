import { useState, useRef, useCallback, useEffect } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import { useTranslation } from 'react-i18next'
import GraphTrace from './GraphTrace.jsx'
import Rise from './Rise'
import { isGraphTrace, formatMs } from './graphTrace'
import { currentStage } from './liveTrace'

// Label and description text come from the i18n catalog: stages.<key>.label / .description
const STAGE_ICONS = {
  stage0: 'health_and_safety',
  content_check: 'filter_alt',
  intent: 'psychology_alt',
  stage1: 'analytics',
  stage2: 'database',
  stage3: 'psychology',
  openfda_lookup: 'medication',
  stage4: 'published_with_changes',
}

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
 */
export default function ReasoningTrace({ trace, isStreaming, isOpen, onToggle, width, onWidthChange, isMobile = false }) {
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

  // The legacy pipeline reports a latency per stage; their sum is its total. The graph pipeline reports its own total.
  const legacyTotal = trace?.latencies ? Object.values(trace.latencies).reduce((a, b) => a + b, 0) : 0

  if (!isOpen && !isMobile) {
    return (
      <aside className="bg-surface-container-low h-full border-l border-outline-variant flex flex-col items-center py-3 gap-3 shrink-0" style={{ width: 48 }}>
        <button
          type="button"
          onClick={onToggle}
          title={t('trace.show')}
          aria-label={t('trace.show')}
          className="w-9 h-9 rounded-lg flex items-center justify-center text-on-surface-variant hover:text-on-surface hover:bg-surface-container transition-colors"
        >
          <span className="material-symbols-outlined text-[20px]" aria-hidden="true">left_panel_open</span>
        </button>
        <span
          className="text-label-sm text-on-surface-variant select-none"
          style={{ writingMode: 'vertical-rl', textOrientation: 'mixed', transform: 'rotate(180deg)' }}
        >
          {t('trace.vertical')}
        </span>
      </aside>
    )
  }

  return (
    <aside
      className={`bg-surface-container-low h-full flex flex-col shrink-0 relative ${isMobile ? 'w-full' : 'border-l border-outline-variant'}`}
      style={isMobile ? undefined : { width }}
      aria-label={t('trace.title')}
    >
      {!isMobile && (
        <div
          onMouseDown={handleDragMouseDown}
          className="absolute left-0 top-0 bottom-0 w-1.5 -ml-[3px] cursor-col-resize hover:bg-primary/25 transition-colors z-20"
          title={t('trace.resize')}
        />
      )}

      <div className="pl-4 pr-2 h-12 border-b border-outline-variant flex items-center justify-between gap-2 shrink-0">
        <div className="flex items-center gap-2 text-on-surface min-w-0">
          <span className="material-symbols-outlined text-[20px] text-primary shrink-0" aria-hidden="true">account_tree</span>
          <h3 className="text-label-md font-semibold truncate">{t('trace.title')}</h3>
          {isStreaming && (
            <span className="flex shrink-0 text-primary" title={t('trace.live')}>
              <span className="material-symbols-outlined text-[16px] animate-spin" aria-hidden="true">progress_activity</span>
              <span className="sr-only">{t('trace.live')}</span>
            </span>
          )}
        </div>
        {!isMobile && (
          <button
            type="button"
            onClick={onToggle}
            title={t('trace.collapse')}
            aria-label={t('trace.collapse')}
            className="w-8 h-8 rounded-lg flex items-center justify-center text-on-surface-variant hover:text-on-surface hover:bg-surface-container transition-colors"
          >
            <span className="material-symbols-outlined text-[18px]" aria-hidden="true">left_panel_close</span>
          </button>
        )}
      </div>

      <div className="px-4 py-2 border-b border-outline-variant shrink-0">
        <p className="text-body-sm text-on-surface-variant">
          {isStreaming
            ? (stage ? t(`stages.${stage}.running`, { defaultValue: t('stages.graphThinking') }) : t('stages.graphThinking'))
            : !trace
            ? t('trace.waiting')
            : trace.graph
              ? t('trace.graph.variant', { variant: t(`trace.graph.variants.${trace.graph.variant}`, { defaultValue: trace.graph.variant }) })
              : <>
                  {t('trace.iterations', { count: trace.iterations || 1 })}
                  {legacyTotal > 0 && <span className="tabular">, {formatMs(legacyTotal)} {t('trace.total')}</span>}
                </>}
        </p>
      </div>

      <div {...scrollProps} className="flex-1 overflow-y-auto p-4 space-y-4">
        {isStreaming && !trace?.live?.rows.length ? null /* empty until the first agent is done */ : !trace ? (
          <div className="flex flex-col items-center gap-3 text-center text-on-surface-variant mt-10">
            <span className="material-symbols-outlined text-[40px] text-outline" aria-hidden="true">troubleshoot</span>
            <p className="text-body-sm max-w-[26ch]">{t('trace.empty')}</p>
          </div>
        ) : isGraphTrace(trace) ? (
          <GraphTrace trace={trace} />
        ) : (
          Object.keys(STAGE_ICONS)
            .filter((key) => trace[key])
            .map((stageKey, index, arr) => (
              <TraceStageRow
                key={stageKey}
                meta={{ icon: STAGE_ICONS[stageKey], label: t(`stages.${stageKey}.label`), description: t(`stages.${stageKey}.description`) }}
                data={trace[stageKey]}
                latency_ms={trace.latencies?.[stageKey] ?? null}
                row={trace.live?.rows.find((r) => r.node === stageKey)}
                isLast={index === arr.length - 1}
              />
            ))
        )}
      </div>
    </aside>
  )
}

function TraceStageRow({ meta, data, isLast, latency_ms, row }) {
  const { t } = useTranslation()
  const [detailOpen, setDetailOpen] = useState(false)

  return (
    <Rise at={row?.at} delay={row?.delay} className="flex gap-3">
      <div className="flex flex-col items-center">
        <div className="w-8 h-8 rounded-full bg-surface flex items-center justify-center shrink-0 z-10 border border-outline-variant">
          <span className="material-symbols-outlined text-[16px] text-primary" aria-hidden="true">{meta.icon}</span>
        </div>
        {!isLast && <div className="w-px h-full bg-outline-variant my-1" />}
      </div>
      <div className="flex flex-col gap-1 pb-3 w-full min-w-0">
        <div className="flex justify-between items-start gap-2">
          <div className="flex flex-col min-w-0">
            <span className="text-label-md text-on-surface">{meta.label}</span>
            <span className="text-body-sm text-on-surface-variant leading-snug">{meta.description}</span>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            {latency_ms != null && <span className="text-label-sm font-mono tabular text-on-surface-variant">{formatMs(latency_ms)}</span>}
            {data && (
              <button
                type="button"
                onClick={() => setDetailOpen(!detailOpen)}
                aria-expanded={detailOpen}
                className="text-label-sm text-primary hover:bg-primary-container px-2 py-1 rounded-md transition-colors"
              >
                {detailOpen ? t('trace.hide') : t('trace.view')}
              </button>
            )}
          </div>
        </div>

        <AnimatePresence>
          {detailOpen && data && (
            <motion.div
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              transition={{ duration: 0.15 }}
              className="overflow-hidden"
            >
              <pre className="mt-2 p-3 bg-surface-container rounded-lg text-[12px] font-mono text-on-surface-variant overflow-x-auto whitespace-pre-wrap break-words max-h-[250px] overflow-y-auto">
                {JSON.stringify(data, null, 2)}
              </pre>
            </motion.div>
          )}
        </AnimatePresence>
      </div>
    </Rise>
  )
}
