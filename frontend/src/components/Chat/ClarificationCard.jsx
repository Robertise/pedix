import { useId, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { ANSWERS, composeReply, hasAnswer } from './graphTrace'

/**
 * Follow-up questions from the assistant: numbered, each answered Yes / No / Not sure, plus one optional note.
 * There is no cap on the number of questions and none of them is required: whatever stays unanswered is "unknown"
 * for the rule engine, and the answers only serve as extra reference. Nothing is sent until the parent presses
 * Send (or Skip), so a mis-tap never fires a reply.
 */
export default function ClarificationCard({ items, disabled, onSubmit }) {
  const { t } = useTranslation()
  const uid = useId()
  const [answers, setAnswers] = useState(() => items.map(() => null))
  const [freeText, setFreeText] = useState('')
  const canSend = !disabled && hasAnswer(answers, freeText)

  const pick = (i, value) => setAnswers((prev) => prev.map((a, j) => (j === i ? (a === value ? null : value) : a)))
  const send = () => canSend && onSubmit(composeReply(items, answers, freeText, t))
  const skip = () => !disabled && onSubmit(t('chat.clarifySkipMessage'))

  return (
    <section
      className="w-full max-w-[34rem] overflow-hidden rounded-2xl border border-outline-variant bg-surface-container-lowest shadow-soft"
      data-testid="clarification-card"
      aria-label={t('chat.clarifyTitle')}
    >
      <header className="flex items-center gap-2.5 border-b border-outline-variant px-4 py-3">
        <span className="material-symbols-outlined text-[22px] text-primary" aria-hidden="true">stethoscope</span>
        <h3 className="min-w-0 flex-1 text-body-md font-semibold text-on-surface">{t('chat.clarifyTitle')}</h3>
        <span className="rounded-full bg-accent-wash px-2.5 py-0.5 text-label-sm text-primary">
          {t('chat.clarifyCount', { count: items.length })}
        </span>
      </header>

      <div className="flex max-h-[60vh] flex-col gap-4 overflow-y-auto px-4 py-4">
        <p className="text-body-sm text-on-surface-variant">{t('chat.clarifyLead')}</p>

        <ol className="flex flex-col gap-4">
          {items.map((item, i) => {
            const labelId = `${uid}-q${i}`
            return (
              <li key={item.id || i} className="flex flex-col gap-2">
                <p id={labelId} className="text-body-sm font-semibold text-on-surface">
                  {i + 1}. {item.question}
                </p>
                <div role="radiogroup" aria-labelledby={labelId} className="flex flex-wrap gap-x-5 gap-y-1.5">
                  {ANSWERS.map((value, k) => {
                    const active = answers[i] === value
                    return (
                      <button
                        key={value}
                        type="button"
                        role="radio"
                        aria-checked={active}
                        disabled={disabled}
                        onClick={() => pick(i, value)}
                        className="group inline-flex min-h-8 items-center gap-2 rounded-lg text-body-sm text-on-surface transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary disabled:cursor-not-allowed disabled:opacity-50"
                      >
                        <span
                          aria-hidden="true"
                          className={`flex size-[18px] shrink-0 items-center justify-center rounded-full border transition-colors ${
                            active ? 'border-primary' : 'border-outline group-hover:border-primary'
                          }`}
                        >
                          <span className={`size-2.5 rounded-full bg-primary transition-opacity ${active ? 'opacity-100' : 'opacity-0'}`} />
                        </span>
                        {(item.options && item.options[k]) || t(`chat.clarifyAnswer.${value}`)}
                      </button>
                    )
                  })}
                </div>
              </li>
            )
          })}
        </ol>

        <div className="flex flex-col gap-1.5">
          <label htmlFor={`${uid}-note`} className="text-body-sm font-semibold text-on-surface">
            {t('chat.clarifyNoteLabel')}
          </label>
          <textarea
            id={`${uid}-note`}
            value={freeText}
            onChange={(e) => setFreeText(e.target.value)}
            disabled={disabled}
            rows={3}
            placeholder={t('chat.clarifyPlaceholder')}
            className="w-full resize-none rounded-xl border border-outline bg-surface px-3 py-2.5 text-body-sm text-on-surface placeholder:text-on-surface-variant/70 focus:border-primary focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-primary disabled:opacity-50"
          />
        </div>

        <div className="flex items-center gap-4">
          <button
            type="button"
            onClick={send}
            disabled={!canSend}
            className={`inline-flex items-center gap-2 rounded-xl px-4 py-2.5 text-label-md transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary ${
              canSend
                ? 'bg-primary text-on-primary hover:bg-surface-tint'
                : 'cursor-not-allowed bg-surface-container-high text-on-surface-variant/60'
            }`}
          >
            {t('chat.clarifySend')}
            <svg viewBox="0 0 20 20" className="size-4" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="M17.5 2.5 9 11M17.5 2.5l-5.5 15-3-6.5L2.5 8z" />
            </svg>
          </button>
          <button
            type="button"
            onClick={skip}
            disabled={disabled}
            className="rounded-lg px-1 py-1 text-body-sm text-on-surface-variant underline-offset-4 hover:text-on-surface hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary disabled:opacity-40"
          >
            {t('chat.clarifySkip')}
          </button>
        </div>
      </div>

      <footer className="border-t border-outline-variant bg-surface-container-low px-4 py-2.5">
        <p className="flex items-start gap-2 text-label-sm text-on-surface-variant">
          <span className="material-symbols-outlined text-[16px] leading-4" aria-hidden="true">info</span>
          {t('chat.demoNote')}
        </p>
      </footer>
    </section>
  )
}
