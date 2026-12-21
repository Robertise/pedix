import { useState } from 'react'
import ReactMarkdown from 'react-markdown'
import UrgencyBadge from './UrgencyBadge'
import CitedSources from './CitedSources'
import PreVisitChecklist from './PreVisitChecklist'
import ClarificationCard from './ClarificationCard'
import { GRAPH_NODE_ICONS, GRAPH_NODE_ORDER } from './graphTrace'
import { useTranslation } from 'react-i18next'
import { reactionLabel } from '../../i18n/meddra'

const MARKDOWN_STYLES = "space-y-3 [&>ul]:list-disc [&>ul]:ml-5 [&>ul>li]:pl-1 [&>ul>li]:mt-1 [&>ol]:list-decimal [&>ol]:ml-5 [&>ol>li]:pl-1 [&>ol>li]:mt-1 [&>p]:leading-relaxed text-xs sm:text-sm md:text-body-md font-normal"

// STAGE_ORDER strings must match StageNames constants in backend/agent/models.py exactly.
// If backend stage name changes, update here too.
const STAGE_ORDER = ['stage0', 'content_check', 'intent', 'stage1', 'stage2', 'stage3', 'openfda_lookup', 'stage4', 'stage5']
const STAGE_ICONS = {
  stage0: 'health_and_safety',
  content_check: 'filter_alt',
  intent: 'psychology_alt',
  stage1: 'analytics',
  stage2: 'database',
  stage3: 'psychology',
  openfda_lookup: 'medication',
  stage4: 'published_with_changes',
  stage5: 'edit_note',
}

// `lastMessage` (English text from the server) is deliberately ignored: progress text comes
// from the i18n catalog so it follows the UI language.
function StreamingPlaceholder({ trace = {}, latencies = {} }) {
  const { t } = useTranslation()
  // Graph pipeline: node names arrive in the order they finish; legacy pipeline: fixed stage order.
  const graphStages = GRAPH_NODE_ORDER.filter(s => s in trace)
  const isGraph = graphStages.length > 0
  const completedStages = isGraph ? graphStages : STAGE_ORDER.filter(s => s in trace)
  const nextStage = isGraph ? null : STAGE_ORDER.find(s => !(s in trace))

  return (
    <div className="flex flex-col gap-1.5 py-1">
      {completedStages.map(stage => {
        const lat = latencies[stage]
        return (
          <div key={stage} className="flex items-center gap-2 text-sm text-on-surface-variant">
            <span className="material-symbols-outlined text-emerald-500 text-[15px]">check_circle</span>
            <span className="flex-1">{t(`stages.${stage}.label`)}</span>
            {lat != null && (
              <span className="text-[11px] text-on-surface-variant/50 font-mono tabular-nums">
                {lat < 1000 ? `${lat}ms` : `${(lat / 1000).toFixed(1)}s`}
              </span>
            )}
          </div>
        )
      })}
      {isGraph && (
        <div className="flex items-center gap-2 text-sm text-on-surface-variant mt-0.5">
          <span className="material-symbols-outlined text-primary text-[15px]">{GRAPH_NODE_ICONS.reasoner}</span>
          <span className="flex-1 animate-pulse">{t('stages.graphThinking')}</span>
        </div>
      )}
      {nextStage && (
        <div className="flex items-center gap-2 text-sm text-on-surface-variant mt-0.5">
          <span className="material-symbols-outlined text-primary text-[15px]">
            {STAGE_ICONS[nextStage]}
          </span>
          <span className="flex-1 animate-pulse">
            {t(`stages.${nextStage}.running`)}
          </span>
          <span className="flex gap-0.5">
            <span className="w-1 h-1 rounded-full bg-primary animate-bounce" style={{ animationDelay: '0ms' }} />
            <span className="w-1 h-1 rounded-full bg-primary animate-bounce" style={{ animationDelay: '150ms' }} />
            <span className="w-1 h-1 rounded-full bg-primary animate-bounce" style={{ animationDelay: '300ms' }} />
          </span>
        </div>
      )}
    </div>
  )
}

function generateTraceSummary(content, t) {
  const type = content.type
  if (['greeting', 'error', 'emergency', 'general', 'confirmation', 'clarification'].includes(type)) {
    return t(`trace.summary.${type}`)
  }
  if (type === 'recommendation' && content.reasoning_trace?.graph) {
    const g = content.reasoning_trace.graph
    return t('trace.summary.graph', { count: g.llm_calls ?? 0, seconds: ((g.total_ms ?? 0) / 1000).toFixed(1) })
  }
  if (type === 'recommendation') {
    const trace = content.reasoning_trace || {}
    let items = []
    if (trace.stage1) items.push(t('trace.summary.analyzed'))
    if (trace.stage2) {
      const n = trace.stage2.chunks_retrieved
      items.push(n ? t('trace.summary.retrievedN', { count: n }) : t('trace.summary.retrieved'))
    }
    if (trace.stage3) items.push(t('trace.summary.reasoned'))

    if (items.length > 0) {
      items[0] = items[0].charAt(0).toUpperCase() + items[0].slice(1)
      if (items.length === 1) return items[0]
      if (items.length === 2) return `${items[0]}${t('trace.summary.and')}${items[1]}`
      return `${items.slice(0, -1).join(', ')}${t('trace.summary.andLast')}${items[items.length - 1]}`
    }
    return t('trace.summary.recDefault')
  }
  return t('trace.summary.default')
}

/**
 * MessageBubble — renders a single conversation turn.
 *
 * Design: ChatGPT/Claude style — no user/AI avatar icons.
 *   • User messages: bubble aligned right, surface-container background
 *   • AI messages:   text rendered directly on page background (no floating bubble)
 */
export default function MessageBubble({ role, content, onQuickReply, onConfirmReply, isLastMessage, loading, isSelected, onSelectTrace }) {
  const { t } = useTranslation()
  const [isHovered, setIsHovered] = useState(false)

  if (role === 'user') {
    return (
      <div className="flex justify-end max-w-[52rem] mx-auto w-full">
        <div className="bg-surface-container text-on-surface px-3 py-2 sm:px-md sm:py-sm rounded-2xl rounded-tr-[4px] text-xs sm:text-body-sm md:text-body-md font-medium whitespace-pre-wrap max-w-[88%] md:max-w-[75%] shadow-sm">
          {content}
        </div>
      </div>
    )
  }

  // Determine whether this message has a trace that can be selected
  const hasTrace = content?.reasoning_trace || content?.type === 'streaming'
  const isCompletedTrace = hasTrace && content?.type !== 'streaming'

  // Agent response — rendered directly on page, no bubble wrapper or icon
  return (
    <div className="max-w-[52rem] mx-auto w-full flex flex-col items-start">
      {/* Subtle Trace summary text (Claude-style) */}
      {onSelectTrace && isCompletedTrace && (
        <button
          onClick={onSelectTrace}
          onMouseEnter={() => setIsHovered(true)}
          onMouseLeave={() => setIsHovered(false)}
          className="mb-1.5 text-[11px] sm:text-[13px] leading-relaxed transition-colors duration-300 text-left cursor-pointer flex items-center"
          style={{
            color: isHovered ? 'var(--color-on-surface-variant)' : '#9ca3af',
          }}
        >
          <span>{generateTraceSummary(content, t)}</span>
          <span 
            className="font-mono text-[10px] sm:text-[11px] leading-none mt-[1px] inline-block overflow-hidden transition-all duration-300 ease-out"
            style={{
              opacity: isHovered ? 1 : 0,
              maxWidth: isHovered ? '12px' : '0px',
              marginLeft: isHovered ? '6px' : '0px',
              transform: isHovered ? 'translateX(0)' : 'translateX(-6px)'
            }}
          >
            &gt;
          </span>
        </button>
      )}
      
      <div className="w-full relative">
        <AgentResponseCard
          response={content}
          onQuickReply={onQuickReply}
          onConfirmReply={onConfirmReply}
          isLastMessage={isLastMessage}
          loading={loading}
        />
      </div>
    </div>
  )
}

function AgentResponseCard({ response, onQuickReply, onConfirmReply, isLastMessage, loading }) {
  const { t, i18n } = useTranslation()
  if (!response) return null

  // ── Streaming placeholder ─────────────────────────────────────────────────
  if (response.type === 'streaming') {
    return (
      <StreamingPlaceholder
        trace={response.trace}
        latencies={response.latencies}
      />
    )
  }

  // ── Greeting response ──────────────────────────────────────────────────────
  if (response.type === 'greeting') {
    return (
      <div className={`text-xs sm:text-sm md:text-body-md text-on-surface ${MARKDOWN_STYLES}`}>
        <ReactMarkdown>{response.parent_message}</ReactMarkdown>
      </div>
    )
  }

  // ── General response ───────────────────────────────────────────────────────
  if (response.type === 'general') {
    return (
      <div className="flex flex-col gap-sm sm:gap-md">
        <div className="flex items-center gap-xs text-on-surface-variant">
          <span className="material-symbols-outlined text-[15px]">menu_book</span>
          <span className="text-[10px] sm:text-label-sm font-label-sm uppercase tracking-wider">{t('chat.generalKnowledge')}</span>
        </div>
        <div className={`text-xs sm:text-sm md:text-body-md text-on-surface ${MARKDOWN_STYLES}`}>
          <ReactMarkdown>{response.parent_message}</ReactMarkdown>
        </div>
        {response.cited_sources?.length > 0 && (
          <CitedSources sources={response.cited_sources} />
        )}
        <div className="text-[10px] sm:text-label-sm text-on-surface-variant text-center mt-1">
          {t('chat.generalDisclaimer')}
        </div>
      </div>
    )
  }

  // ── Confirmation response ──────────────────────────────────────────────────
  if (response.type === 'confirmation') {
    const TOKEN_MAP = ['__CONFIRM_TRIAGE__', '__CONFIRM_GENERAL__']
    const buttonsDisabled = !isLastMessage || loading
    return (
      <div className="flex flex-col gap-sm">
        <p className="text-xs sm:text-sm md:text-body-md text-on-surface">
          {response.parent_message}
        </p>
        {response.confirmation_options?.map((option, i) => (
          <button
            key={i}
            onClick={() => !buttonsDisabled && onConfirmReply?.(option, TOKEN_MAP[i])}
            disabled={buttonsDisabled}
            className={`w-full text-left rounded-xl px-3 py-2 text-xs sm:text-sm md:text-body-md shadow-sm ${
              buttonsDisabled
                ? 'bg-surface-container/50 text-on-surface-variant/40 opacity-50 cursor-not-allowed'
                : 'bg-surface-container text-on-surface cursor-pointer'
            }`}
          >
            {option}
          </button>
        ))}
      </div>
    )
  }

  // ── Error response ─────────────────────────────────────────────────────────
  if (response.type === 'error') {
    return (
      <div className="bg-error-container/15 text-on-surface px-3 py-2 sm:px-md sm:py-sm rounded-xl border border-error/20 text-xs sm:text-sm md:text-body-md">
        <p className="text-error font-semibold mb-1 flex items-center gap-1">
          <span className="material-symbols-outlined text-[16px] sm:text-[18px]">error_outline</span>
          {t('chat.errTitle')}
        </p>
        <p className="text-on-surface-variant">{response.reason || t('chat.errUnexpected')}</p>
      </div>
    )
  }

  // ── Emergency response ─────────────────────────────────────────────────────
  if (response.type === 'emergency') {
    return (
      <div className="bg-surface border border-error/30 rounded-[20px] p-md shadow-[0_8px_32px_rgba(0,0,0,0.06)] flex flex-col gap-md w-full">
        <div className="flex flex-col md:flex-row gap-sm bg-error/10 p-sm rounded-xl border border-error/20">
          <div className="bg-error text-on-error flex flex-col items-center justify-center p-sm rounded-lg min-w-[120px]">
            <span className="material-symbols-outlined text-[32px] mb-xs">warning</span>
            <span className="text-label-md font-label-md font-bold uppercase tracking-wider text-center">{t('chat.emergency')}</span>
          </div>
          <div className="flex flex-col justify-center">
            <span className="text-headline-sm font-headline-sm text-error">{t('chat.callEmergency')}</span>
            <span className="text-body-sm font-body-sm text-on-surface-variant mt-1">{response.reason}</span>
          </div>
        </div>

        {response.care_pathway?.immediate_actions?.length > 0 && (
          <div className="flex flex-col gap-sm mt-xs">
            <span className="text-label-md font-label-md text-error">{t('chat.doRightNow')}</span>
            <ul className="space-y-sm">
              {response.care_pathway.immediate_actions.map((action, i) => (
                <li key={i} className="flex items-start gap-sm text-body-md font-body-md text-on-surface">
                  <span className="material-symbols-outlined text-error text-[20px] shrink-0">priority_high</span>
                  <span>{action}</span>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    )
  }

  // ── Clarification request ──────────────────────────────────────────────────
  if (response.type === 'clarification') {
    const buttonsDisabled = !isLastMessage || loading
    return (
      <div className="flex flex-col gap-sm">
        <p className="text-xs sm:text-sm md:text-body-md text-on-surface">
          {t('chat.clarifyIntro')}
        </p>
        {response.clarification_items?.length > 0 ? (
          <ClarificationCard
            key={response.clarification_items.map((i) => i.id).join('|')}
            items={response.clarification_items}
            disabled={buttonsDisabled}
            onSubmit={(text) => onQuickReply?.(text)}
          />
        ) : (<>
        {response.clarification_questions?.length > 0 && (
          <div className="flex flex-col gap-sm">
            {response.clarification_questions.map((q, i) => (
              <div
                key={i}
                className="bg-surface-container shadow-sm p-2.5 sm:p-sm rounded-xl text-xs sm:text-sm md:text-body-md text-on-surface flex items-start gap-2"
              >
                <span className="material-symbols-outlined text-primary text-[16px] sm:text-[18px] shrink-0 mt-[2px]">help_outline</span>
                <span>{q}</span>
              </div>
            ))}
          </div>
        )}

        {/* Quick-tap response options */}
        {response.clarification_options?.length > 0 && (
          <div className="flex flex-col gap-xs sm:gap-sm mt-xs">
            <span className="text-[11px] sm:text-label-sm font-label-sm text-on-surface-variant">{t('chat.selectOption')}</span>
            <div className="flex flex-wrap gap-1.5 sm:gap-sm">
              {response.clarification_options.map((option, idx) => (
                <button
                  key={idx}
                  onClick={() => !buttonsDisabled && onQuickReply?.(option)}
                  disabled={buttonsDisabled}
                  className={`rounded-lg px-2.5 py-1 sm:px-3 sm:py-1.5 text-xs sm:text-body-sm shadow-sm transition-transform active:scale-95 ${
                    buttonsDisabled
                      ? 'bg-surface-container/50 text-on-surface-variant/40 opacity-50 cursor-not-allowed'
                      : 'bg-surface-container text-on-surface cursor-pointer'
                  }`}
                >
                  {option}
                </button>
              ))}
            </div>
          </div>
        )}
        </>)}
      </div>
    )
  }

  // ── Full recommendation ────────────────────────────────────────────────────
  if (response.type === 'recommendation') {
    const { urgency_level, care_pathway, pre_visit_checklist, warning_signs, cited_sources } = response

    return (
      <div className="flex flex-col gap-sm sm:gap-md">
        <div className="bg-transparent p-0.5 overflow-hidden flex flex-col gap-sm sm:gap-md">
          {/* Urgency Badge */}
          {urgency_level && <UrgencyBadge level={urgency_level} />}

          {/* Care Pathway cards */}
          {care_pathway && (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-sm">
              <div className="flex gap-sm p-2.5 sm:p-sm bg-surface-container-low rounded-xl">
                <span className="material-symbols-outlined text-primary text-[24px] sm:text-[28px]">local_hospital</span>
                <div className="flex flex-col">
                  <span className="text-[10px] sm:text-label-sm text-on-surface-variant mb-[1px]">{t('chat.careSetting')}</span>
                  <span className="text-xs sm:text-label-md font-bold text-on-surface">{t(`careSetting.${care_pathway.care_setting}`, { defaultValue: care_pathway.care_setting })}</span>
                </div>
              </div>
              <div className="flex gap-sm p-2.5 sm:p-sm bg-surface-container-low rounded-xl">
                <span className="material-symbols-outlined text-tertiary text-[24px] sm:text-[28px]">schedule</span>
                <div className="flex flex-col">
                  <span className="text-[10px] sm:text-label-sm text-on-surface-variant mb-[1px]">{t('chat.timeframe')}</span>
                  <span className="text-xs sm:text-label-md font-bold text-on-surface">{t('chat.timeframeValue')}</span>
                </div>
              </div>
            </div>
          )}

          {/* Clinical reasoning prose */}
          {care_pathway?.clinical_reasoning && (
            <div className={`text-xs sm:text-body-sm text-on-surface-variant ${MARKDOWN_STYLES}`}>
              <ReactMarkdown>{care_pathway.clinical_reasoning}</ReactMarkdown>
            </div>
          )}

          {/* OpenFDA Medication Safety Card */}
          {care_pathway?.medication_safety && (
            <div className="flex flex-col gap-xs bg-amber-500/10 p-2.5 sm:p-sm rounded-xl border border-amber-500/20">
              <div className="flex items-center gap-xs text-amber-600 dark:text-amber-400 text-xs sm:text-label-md font-bold">
                <span className="material-symbols-outlined text-[18px] sm:text-[20px]">medication</span>
                <span>{t('chat.fdaTitle', { drug: care_pathway.medication_safety.drug_name })}</span>
              </div>
              {care_pathway.medication_safety.error ? (
                <p className="text-xs sm:text-body-sm text-on-surface-variant italic">
                  {i18n.language === 'vi' ? t('chat.fdaError') : care_pathway.medication_safety.error}
                </p>
              ) : care_pathway.medication_safety.top_reactions?.length > 0 ? (
                <div className="flex flex-col gap-xs mt-xs">
                  <p className="text-xs sm:text-body-sm text-on-surface-variant">
                    {t('chat.fdaTop', { total: care_pathway.medication_safety.total_pediatric_reports })}
                  </p>
                  <div className="flex flex-wrap gap-xs">
                    {care_pathway.medication_safety.top_reactions.map((rx, idx) => (
                      <span key={idx} className="bg-surface-container px-2 py-0.5 rounded-md text-[10px] sm:text-xs text-on-surface">
                        {reactionLabel(rx.reaction, i18n.language)} ({rx.count})
                      </span>
                    ))}
                  </div>
                </div>
              ) : (
                <p className="text-xs sm:text-body-sm text-on-surface-variant">
                  {t('chat.fdaNone')}
                </p>
              )}
              <p className="text-[10px] sm:text-[11px] text-on-surface-variant/60 mt-xs">
                {t('chat.fdaDisclaimer')}
              </p>
            </div>
          )}

          <div className="w-full h-px bg-black/10 dark:bg-white/15 my-xs" />

          {/* Actions & Warnings */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-sm sm:gap-md">
            {care_pathway?.immediate_actions?.length > 0 && (
              <div className="flex flex-col gap-2 p-2.5 sm:p-sm bg-[#0ea5e9]/10 rounded-xl border-none">
                <span className="text-xs sm:text-label-md font-bold text-on-surface">{t('chat.whatYouCanDo')}</span>
                <ul className="space-y-1.5 sm:space-y-sm">
                  {care_pathway.immediate_actions.map((action, i) => (
                    <li key={i} className="flex items-start gap-2 text-xs sm:text-body-sm text-on-surface-variant">
                      <span className="material-symbols-outlined text-primary text-[16px] sm:text-[20px] shrink-0 mt-[1px]">check_circle</span>
                      <span>{action}</span>
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {warning_signs?.length > 0 && (
              <div className="flex flex-col gap-2 p-2.5 sm:p-sm bg-[#ef4444]/10 rounded-xl border-none">
                <span className="text-xs sm:text-label-md font-bold text-error">{t('chat.warningSigns')}</span>
                <ul className="space-y-1 sm:space-y-[4px]">
                  {warning_signs.map((sign, i) => (
                    <li key={i} className="flex items-center gap-1.5 text-xs sm:text-body-sm text-on-surface-variant">
                      <span className="w-1.5 h-1.5 rounded-full bg-error shrink-0"></span> {sign}
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>

          <PreVisitChecklist items={pre_visit_checklist} />
          <CitedSources sources={cited_sources} />

          <div className="bg-transparent p-xs text-[10px] sm:text-label-sm text-on-surface-variant text-center mt-1">
            {t('chat.notDiagnosis')}
          </div>
        </div>
      </div>
    )
  }

  // Fallback for plain text
  return (
    <div className="text-xs sm:text-sm md:text-body-md text-on-surface whitespace-pre-wrap">
      {typeof response === 'string' ? response : JSON.stringify(response)}
    </div>
  )
}
