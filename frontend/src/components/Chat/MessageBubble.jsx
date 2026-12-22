import ReactMarkdown from 'react-markdown'
import { AnimatePresence, motion } from 'framer-motion'
import { useTranslation } from 'react-i18next'
import AnswerCard, { PROSE } from './AnswerCard'
import CitedSources from './CitedSources'
import ClarificationCard from './ClarificationCard'
import EmergencyCard from './EmergencyCard'
import Rise from './Rise'
import StatusRing from './StatusRing'
import { formatMs, timelineRows, toCardItems } from './graphTrace'
import { currentStage, turnTotals } from './liveTrace'

// What the backend expects before the option a parent picks when their intent was unclear, in the order of the options.
const CONFIRM_TOKENS = ['__CONFIRM_TRIAGE__', '__CONFIRM_GENERAL__']

/** The settled care level of a message, or null: only then may the ring take a level's colour. */
function levelOf(content) {
  if (content?.type === 'emergency') return 'emergency'
  return content?.type === 'recommendation' ? content.urgency_level : null
}

/** One line saying what Pedix is doing right now. The next step replaces the last one with a short fade. */
function WorkingLine({ live }) {
  const { t } = useTranslation()
  const stage = currentStage(live)
  const text = stage ? t(`stages.${stage}.running`, { defaultValue: t('stages.graphThinking') }) : t('stages.graphThinking')
  return (
    <span role="status" aria-live="polite" className="min-w-0 text-body-sm font-medium text-on-surface">
      <AnimatePresence mode="wait" initial={false}>
        <motion.span
          key={text}
          className="inline-block"
          initial={{ opacity: 0, y: 5 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: -5 }}
          transition={{ duration: 0.16 }}
        >
          {text}
        </motion.span>
      </AnimatePresence>
    </span>
  )
}

/** What was done for this answer, in a few words. Opens the steps behind it. */
function TraceLine({ content, isSelected, onClick }) {
  const { t } = useTranslation()
  const { ms } = turnTotals(content.reasoning_trace)
  const steps = timelineRows(content.reasoning_trace).length
  const text = {
    clarification: () => t('trace.summary.clarification', { count: toCardItems(content).length }),
    recommendation: () => (steps > 0 && ms != null
      ? t('trace.summary.recommendation', { count: steps, time: formatMs(ms) })
      : t('trace.summary.default')),
  }[content.type]?.() ?? t([`trace.summary.${content.type}`, 'trace.summary.default'])

  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={Boolean(isSelected)}
      title={t('trace.show')}
      className="group inline-flex min-h-9 min-w-0 items-center gap-0.5 rounded-full py-1 pl-2.5 pr-1.5 text-left text-body-sm text-on-surface-variant transition-colors hover:bg-surface-container hover:text-on-surface focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
    >
      <span className="min-w-0">{text}</span>
      <span className="material-symbols-outlined shrink-0 text-[18px] transition-transform group-hover:translate-x-0.5" aria-hidden="true">chevron_right</span>
    </button>
  )
}

/**
 * One turn of the conversation: the parent's words in a bubble on the right, or Pedix's answer on the left, led by the
 * status ring and one line about how it was made.
 */
export default function MessageBubble({
  role, content, onQuickReply, isLastMessage, loading, isSelected, onSelectTrace, savedCard, onSaveCard,
}) {
  if (role === 'user') {
    return (
      <div className="flex justify-end">
        <div className="max-w-[88%] whitespace-pre-wrap break-words rounded-[24px] rounded-br-md bg-primary-container px-5 py-3 text-body-md text-on-primary-container md:max-w-[78%]">
          {content}
        </div>
      </div>
    )
  }

  const working = content?.type === 'streaming'
  const live = content?.trace?.live
  return (
    <div className="flex flex-col gap-2">
      <div className="flex items-center gap-1">
        <StatusRing working={working} level={levelOf(content)} className="mr-1" />
        {working
          ? <WorkingLine live={live} />
          : content?.reasoning_trace
            ? <TraceLine content={content} isSelected={isSelected} onClick={onSelectTrace} />
            : <span className="px-2 text-body-sm font-medium text-on-surface">Pedix</span>}
      </div>
      <div className="min-w-0 md:pl-12">
        {working
          ? <FinishedSteps live={live} />
          : (
            <Rise at={content?.reasoning_trace?.live?.endedAt}>
              <Response
                response={content}
                onQuickReply={onQuickReply}
                isLastMessage={isLastMessage}
                loading={loading}
                savedCard={savedCard}
                onSaveCard={onSaveCard}
              />
            </Rise>
          )}
      </div>
    </div>
  )
}

/** Below 1280px there is no panel beside the chat, so the finished steps appear here while Pedix works. */
function FinishedSteps({ live }) {
  const { t } = useTranslation()
  if (!live?.rows.length) return null
  return (
    <ul className="flex flex-col gap-1.5 pl-2 md:pl-0 xl:hidden">
      {live.rows.map((row) => (
        <Rise as="li" key={row.id} at={row.at} delay={row.delay} className="flex items-center gap-2 text-body-sm text-on-surface-variant">
          <span className="material-symbols-outlined text-[16px] text-self-care" aria-hidden="true">check</span>
          <span className="min-w-0">{t(`stages.${row.node}.label`, { defaultValue: row.node })}</span>
          {row.ms != null && <span className="font-mono text-[12px] tabular">{formatMs(row.ms)}</span>}
        </Rise>
      ))}
    </ul>
  )
}

function Response({ response, onQuickReply, isLastMessage, loading, savedCard, onSaveCard }) {
  const { t } = useTranslation()
  if (!response) return null
  const locked = !isLastMessage || loading

  switch (response.type) {
    case 'greeting':
      return <div className={PROSE}><ReactMarkdown>{response.parent_message}</ReactMarkdown></div>

    case 'general':
      return (
        <div className="flex flex-col gap-4">
          <div className={PROSE}><ReactMarkdown>{response.parent_message}</ReactMarkdown></div>
          <CitedSources sources={response.cited_sources} />
          <p className="text-label-sm font-normal leading-5 text-on-surface-variant">{t('chat.generalDisclaimer')}</p>
        </div>
      )

    case 'confirmation':
      return (
        <div className="flex flex-col gap-3">
          <p className="text-body-md text-on-surface">{response.parent_message}</p>
          <div className="flex flex-wrap gap-2">
            {response.confirmation_options?.map((option, i) => (
              <button
                key={option}
                type="button"
                disabled={locked}
                onClick={() => onQuickReply?.(`${CONFIRM_TOKENS[i]} ${option}`, option)}
                className="min-h-10 rounded-[20px] border border-outline-soft bg-surface px-4 py-2 text-left text-body-sm text-on-surface transition-colors enabled:hover:border-primary enabled:hover:bg-accent-wash focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary disabled:cursor-not-allowed disabled:opacity-55"
              >
                {option}
              </button>
            ))}
          </div>
        </div>
      )

    case 'error':
      return (
        <div role="alert" className="flex items-start gap-3 rounded-2xl bg-error-container px-4 py-3.5 text-on-error-container">
          <span className="material-symbols-outlined mt-0.5 text-[20px]" aria-hidden="true">error</span>
          <div className="min-w-0 text-body-sm">
            <p className="font-semibold">{t('chat.errTitle')}</p>
            <p>{response.reason || t('chat.errUnexpected')}</p>
          </div>
        </div>
      )

    case 'emergency':
      return <EmergencyCard response={response} />

    case 'clarification': {
      const items = toCardItems(response)
      // Only real items have ids the backend knows; for plain question texts the reply is read as text.
      const structured = response.clarification_items?.length > 0
      return (
        <ClarificationCard
          key={items.map((i) => i.id).join('|')}
          items={items}
          disabled={locked}
          answered={!isLastMessage}
          saved={savedCard}
          onSave={onSaveCard}
          onSubmit={(text, extra, shortText) => onQuickReply?.(text, shortText, structured ? extra : undefined)}
        />
      )
    }

    case 'recommendation':
      return <AnswerCard response={response} />

    default:
      return (
        <div className="whitespace-pre-wrap text-body-md text-on-surface">
          {typeof response === 'string' ? response : JSON.stringify(response)}
        </div>
      )
  }
}
