import ReactMarkdown from 'react-markdown'
import UrgencyBadge from './UrgencyBadge'
import CitedSources from './CitedSources'
import PreVisitChecklist from './PreVisitChecklist'
import ClarificationCard from './ClarificationCard'
import { GRAPH_NODE_ORDER, formatMs } from './graphTrace'
import { useTranslation } from 'react-i18next'
import { reactionLabel } from '../../i18n/meddra'

const MARKDOWN_STYLES = "space-y-3 [&>ul]:list-disc [&>ul]:ml-5 [&>ul>li]:pl-1 [&>ul>li]:mt-1 [&>ol]:list-decimal [&>ol]:ml-5 [&>ol>li]:pl-1 [&>ol>li]:mt-1 [&>p]:leading-relaxed [&_strong]:font-semibold [&_strong]:text-on-surface text-body-md font-normal"

// STAGE_ORDER strings must match StageNames constants in backend/agent/models.py exactly.
// If backend stage name changes, update here too.
const STAGE_ORDER = ['stage0', 'content_check', 'intent', 'stage1', 'stage2', 'stage3', 'openfda_lookup', 'stage4', 'stage5']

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
    <div className="flex flex-col gap-2 py-1" role="status" aria-live="polite">
      {completedStages.map(stage => {
        const lat = latencies[stage]
        return (
          <div key={stage} className="flex items-center gap-2 text-body-sm text-on-surface-variant">
            <span className="material-symbols-outlined text-self-care text-[16px]" aria-hidden="true">check_circle</span>
            <span className="flex-1">{t(`stages.${stage}.label`)}</span>
            {lat != null && <span className="text-label-sm text-on-surface-variant font-mono tabular">{formatMs(lat)}</span>}
          </div>
        )
      })}
      {isGraph && (
        <div className="flex items-center gap-2 text-body-sm text-on-surface">
          <span className="material-symbols-outlined text-primary text-[16px] animate-spin" aria-hidden="true">progress_activity</span>
          <span className="flex-1">{t('stages.graphThinking')}</span>
        </div>
      )}
      {nextStage && (
        <div className="flex items-center gap-2 text-body-sm text-on-surface">
          <span className="material-symbols-outlined text-primary text-[16px] animate-spin" aria-hidden="true">progress_activity</span>
          <span className="flex-1">{t(`stages.${nextStage}.running`)}</span>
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

  if (role === 'user') {
    return (
      <div className="flex justify-end max-w-[48rem] mx-auto w-full">
        <div className="bg-primary-container text-on-primary-container px-4 py-2.5 rounded-2xl rounded-br-md text-body-md whitespace-pre-wrap max-w-[88%] md:max-w-[75%]">
          {content}
        </div>
      </div>
    )
  }

  // Determine whether this message has a trace that can be selected
  const hasTrace = content?.reasoning_trace || content?.type === 'streaming'
  const isCompletedTrace = hasTrace && content?.type !== 'streaming'

  // Agent response: rendered directly on the page, no bubble wrapper
  return (
    <div className="max-w-[48rem] mx-auto w-full flex flex-col items-start">
      {onSelectTrace && isCompletedTrace && (
        <button
          type="button"
          onClick={onSelectTrace}
          aria-pressed={Boolean(isSelected)}
          className={`mb-2 text-label-sm text-left rounded-md px-1.5 py-0.5 -ml-1.5 flex items-center gap-1 transition-colors hover:bg-surface-container ${isSelected ? 'text-primary' : 'text-on-surface-variant'}`}
        >
          <span className="material-symbols-outlined text-[16px]" aria-hidden="true">account_tree</span>
          <span>{generateTraceSummary(content, t)}</span>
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
      <div className={`text-on-surface ${MARKDOWN_STYLES}`}>
        <ReactMarkdown>{response.parent_message}</ReactMarkdown>
      </div>
    )
  }

  // ── General response ───────────────────────────────────────────────────────
  if (response.type === 'general') {
    return (
      <div className="flex flex-col gap-3">
        <div className="flex items-center gap-1.5 text-on-surface-variant">
          <span className="material-symbols-outlined text-[16px]" aria-hidden="true">menu_book</span>
          <span className="text-label-sm">{t('chat.generalKnowledge')}</span>
        </div>
        <div className={`text-on-surface ${MARKDOWN_STYLES}`}>
          <ReactMarkdown>{response.parent_message}</ReactMarkdown>
        </div>
        {response.cited_sources?.length > 0 && <CitedSources sources={response.cited_sources} />}
        <p className="text-label-sm text-on-surface-variant">{t('chat.generalDisclaimer')}</p>
      </div>
    )
  }

  // ── Confirmation response ──────────────────────────────────────────────────
  if (response.type === 'confirmation') {
    const TOKEN_MAP = ['__CONFIRM_TRIAGE__', '__CONFIRM_GENERAL__']
    const buttonsDisabled = !isLastMessage || loading
    return (
      <div className="flex flex-col gap-2.5">
        <p className="text-body-md text-on-surface">{response.parent_message}</p>
        {response.confirmation_options?.map((option, i) => (
          <button
            key={i}
            type="button"
            onClick={() => !buttonsDisabled && onConfirmReply?.(option, TOKEN_MAP[i])}
            disabled={buttonsDisabled}
            className={`w-full text-left rounded-xl px-4 py-3 text-body-md border transition-colors ${
              buttonsDisabled
                ? 'border-outline-variant text-on-surface-variant opacity-60 cursor-not-allowed'
                : 'border-outline-variant bg-surface text-on-surface hover:border-primary hover:bg-accent-wash cursor-pointer'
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
      <div role="alert" className="bg-error-container text-on-error-container px-4 py-3 rounded-xl text-body-md">
        <p className="font-semibold mb-1 flex items-center gap-1.5">
          <span className="material-symbols-outlined text-[18px]" aria-hidden="true">error</span>
          {t('chat.errTitle')}
        </p>
        <p>{response.reason || t('chat.errUnexpected')}</p>
      </div>
    )
  }

  // ── Emergency response ─────────────────────────────────────────────────────
  if (response.type === 'emergency') {
    return (
      <div role="alert" className="bg-surface border-2 border-emergency rounded-2xl p-4 sm:p-5 flex flex-col gap-4 w-full">
        <div className="flex items-start gap-3">
          <span className="w-11 h-11 rounded-xl bg-emergency text-on-error flex items-center justify-center shrink-0">
            <span className="material-symbols-outlined text-[26px]" aria-hidden="true">emergency</span>
          </span>
          <div className="flex flex-col gap-1 min-w-0">
            <span className="text-label-sm font-semibold text-emergency">{t('chat.emergency')}</span>
            <span className="text-headline-sm text-on-surface">{t('chat.callEmergency')}</span>
            {response.reason && <span className="text-body-sm text-on-surface-variant">{response.reason}</span>}
          </div>
        </div>

        {response.parent_message && (
          <div className={`text-on-surface ${MARKDOWN_STYLES}`}>
            <ReactMarkdown>{response.parent_message}</ReactMarkdown>
          </div>
        )}

        {response.care_pathway?.immediate_actions?.length > 0 && (
          <div className="flex flex-col gap-2">
            <span className="text-label-md font-semibold text-emergency">{t('chat.doRightNow')}</span>
            <ul className="space-y-2">
              {response.care_pathway.immediate_actions.map((action, i) => (
                <li key={i} className="flex items-start gap-2.5 text-body-md text-on-surface">
                  <span className="material-symbols-outlined text-emergency text-[20px] shrink-0" aria-hidden="true">priority_high</span>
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
    if (response.clarification_items?.length > 0) {
      return (
        <ClarificationCard
          key={response.clarification_items.map((i) => i.id).join('|')}
          items={response.clarification_items}
          disabled={buttonsDisabled}
          onSubmit={(text) => onQuickReply?.(text)}
        />
      )
    }
    return (
      <div className="flex flex-col gap-3">
        <p className="text-body-md text-on-surface">{t('chat.clarifyIntro')}</p>
        {response.clarification_questions?.length > 0 && (
          <ol className="flex flex-col gap-2">
            {response.clarification_questions.map((q, i) => (
              <li key={i} className="bg-surface-container-low border border-outline-variant p-3 rounded-xl text-body-md text-on-surface flex items-start gap-2.5">
                <span className="material-symbols-outlined text-primary text-[20px] shrink-0" aria-hidden="true">help</span>
                <span>{q}</span>
              </li>
            ))}
          </ol>
        )}

        {response.clarification_options?.length > 0 && (
          <div className="flex flex-col gap-2">
            <span className="text-label-sm text-on-surface-variant">{t('chat.selectOption')}</span>
            <div className="flex flex-wrap gap-2">
              {response.clarification_options.map((option, idx) => (
                <button
                  key={idx}
                  type="button"
                  onClick={() => !buttonsDisabled && onQuickReply?.(option)}
                  disabled={buttonsDisabled}
                  className={`rounded-lg px-3.5 py-2 text-body-sm border transition-colors ${
                    buttonsDisabled
                      ? 'border-outline-variant text-on-surface-variant opacity-60 cursor-not-allowed'
                      : 'border-outline-variant bg-surface text-on-surface hover:border-primary hover:bg-accent-wash cursor-pointer'
                  }`}
                >
                  {option}
                </button>
              ))}
            </div>
          </div>
        )}
      </div>
    )
  }

  // ── Full recommendation ────────────────────────────────────────────────────
  if (response.type === 'recommendation') {
    const { urgency_level, care_pathway, pre_visit_checklist, warning_signs, cited_sources, parent_message } = response
    // The graph pipeline's Communicator writes the parent-facing text; the legacy pipeline shows its clinical reasoning instead.
    const isGraph = Boolean(response.reasoning_trace?.graph)
    const prose = isGraph && parent_message ? parent_message : care_pathway?.clinical_reasoning
    const why = isGraph && parent_message ? care_pathway?.clinical_reasoning : null
    const fda = care_pathway?.medication_safety
    const hasFda = fda && (fda.drug_name || fda.error || fda.top_reactions)

    return (
      <div className="flex flex-col gap-4 w-full">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
          {urgency_level && <UrgencyBadge level={urgency_level} size="lg" />}
          {care_pathway && (
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-body-sm text-on-surface-variant">
              <span className="flex items-center gap-1.5">
                <span className="material-symbols-outlined text-[18px] text-primary" aria-hidden="true">local_hospital</span>
                <span>{t('chat.careSetting')}:</span>
                <strong className="font-semibold text-on-surface">{t(`careSetting.${care_pathway.care_setting}`, { defaultValue: care_pathway.care_setting })}</strong>
              </span>
              <span className="flex items-center gap-1.5">
                <span className="material-symbols-outlined text-[18px] text-primary" aria-hidden="true">schedule</span>
                <span>{t('chat.timeframe')}:</span>
                <strong className="font-semibold text-on-surface">{t('chat.timeframeValue')}</strong>
              </span>
            </div>
          )}
        </div>

        {prose && (
          <div className={`text-on-surface ${MARKDOWN_STYLES}`}>
            <ReactMarkdown>{prose}</ReactMarkdown>
          </div>
        )}
        {why && (
          <p className="text-body-sm text-on-surface-variant border-l-2 border-outline-variant pl-3">{why}</p>
        )}

        {hasFda && (
          <div className="flex flex-col gap-2 bg-soon-container p-3.5 rounded-xl">
            <div className="flex items-center gap-2 text-soon text-label-md font-semibold">
              <span className="material-symbols-outlined text-[20px]" aria-hidden="true">medication</span>
              <span>{t('chat.fdaTitle', { drug: fda.drug_name })}</span>
            </div>
            {fda.error ? (
              <p className="text-body-sm text-on-surface-variant">{i18n.language === 'vi' ? t('chat.fdaError') : fda.error}</p>
            ) : fda.top_reactions?.length > 0 ? (
              <div className="flex flex-col gap-2">
                <p className="text-body-sm text-on-surface-variant">{t('chat.fdaTop', { total: fda.total_pediatric_reports })}</p>
                <div className="flex flex-wrap gap-1.5">
                  {fda.top_reactions.map((rx, idx) => (
                    <span key={idx} className="bg-surface px-2 py-0.5 rounded-md text-label-sm text-on-surface">
                      {reactionLabel(rx.reaction, i18n.language)} ({rx.count})
                    </span>
                  ))}
                </div>
              </div>
            ) : (
              <p className="text-body-sm text-on-surface-variant">{t('chat.fdaNone')}</p>
            )}
            <p className="text-label-sm text-on-surface-variant">{t('chat.fdaDisclaimer')}</p>
          </div>
        )}

        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          {care_pathway?.immediate_actions?.length > 0 && (
            <div className="flex flex-col gap-2 p-3.5 bg-accent-wash rounded-xl">
              <span className="text-label-md font-semibold text-on-surface">{t('chat.whatYouCanDo')}</span>
              <ul className="space-y-2">
                {care_pathway.immediate_actions.map((action, i) => (
                  <li key={i} className="flex items-start gap-2 text-body-sm text-on-surface">
                    <span className="material-symbols-outlined text-primary text-[18px] shrink-0 mt-px" aria-hidden="true">check_circle</span>
                    <span>{action}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {warning_signs?.length > 0 && (
            <div className="flex flex-col gap-2 p-3.5 bg-emergency-container rounded-xl">
              <span className="text-label-md font-semibold text-emergency">{t('chat.warningSigns')}</span>
              <ul className="space-y-1.5">
                {warning_signs.map((sign, i) => (
                  <li key={i} className="flex items-start gap-2 text-body-sm text-on-surface">
                    <span className="material-symbols-outlined text-emergency text-[18px] shrink-0 mt-px" aria-hidden="true">warning</span>
                    <span>{sign}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>

        <PreVisitChecklist items={pre_visit_checklist} />
        <CitedSources sources={cited_sources} />

        <p className="text-label-sm text-on-surface-variant">{t('chat.notDiagnosis')}</p>
      </div>
    )
  }

  // Fallback for plain text
  return (
    <div className="text-body-md text-on-surface whitespace-pre-wrap">
      {typeof response === 'string' ? response : JSON.stringify(response)}
    </div>
  )
}
