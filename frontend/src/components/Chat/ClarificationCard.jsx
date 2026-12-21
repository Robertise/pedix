import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { ANSWERS, composeReply, hasAnswer } from './graphTrace'

/**
 * Up to 3 yes/no/not-sure questions answered together, with one free-text box and one Send button.
 * Nothing is sent until the parent presses Send (or Skip), so a mis-tap never fires a reply.
 */
export default function ClarificationCard({ items, disabled, onSubmit }) {
  const { t } = useTranslation()
  const [answers, setAnswers] = useState(() => items.map(() => null))
  const [freeText, setFreeText] = useState('')
  const canSend = !disabled && hasAnswer(answers, freeText)

  const pick = (i, value) => setAnswers((prev) => prev.map((a, j) => (j === i ? (a === value ? null : value) : a)))
  const send = () => canSend && onSubmit(composeReply(items, answers, freeText, t))
  const skip = () => !disabled && onSubmit(t('chat.clarifySkipMessage'))

  return (
    <div className="flex flex-col gap-sm" data-testid="clarification-card">
      {items.map((item, i) => (
        <div key={item.id || i} className="bg-surface-container shadow-sm p-2.5 sm:p-sm rounded-xl flex flex-col gap-2">
          <div className="flex items-start gap-2 text-xs sm:text-sm md:text-body-md text-on-surface">
            <span className="material-symbols-outlined text-primary text-[16px] sm:text-[18px] shrink-0 mt-[2px]">help_outline</span>
            <span>{item.question}</span>
          </div>
          <div className="flex flex-wrap gap-1.5" role="group" aria-label={item.question}>
            {ANSWERS.map((value, k) => {
              const active = answers[i] === value
              return (
                <button
                  key={value}
                  type="button"
                  aria-pressed={active}
                  disabled={disabled}
                  onClick={() => pick(i, value)}
                  className={`rounded-lg px-3 py-1.5 text-xs sm:text-body-sm transition-all active:scale-95 ${
                    active ? 'bg-primary text-on-primary shadow' : 'bg-surface-container-high text-on-surface'
                  } ${disabled ? 'opacity-50 cursor-not-allowed' : 'cursor-pointer'}`}
                >
                  {(item.options && item.options[k]) || t(`chat.clarifyAnswer.${value}`)}
                </button>
              )
            })}
          </div>
        </div>
      ))}

      <textarea
        value={freeText}
        onChange={(e) => setFreeText(e.target.value)}
        disabled={disabled}
        rows={2}
        placeholder={t('chat.clarifyPlaceholder')}
        className="w-full rounded-xl bg-surface-container shadow-sm p-sm text-xs sm:text-body-sm text-on-surface placeholder:text-on-surface-variant/60 resize-none outline-none focus:ring-2 focus:ring-primary/40"
      />

      <div className="flex items-center gap-sm">
        <button
          type="button"
          onClick={send}
          disabled={!canSend}
          className={`rounded-full px-4 py-1.5 text-xs sm:text-body-sm font-bold transition-all ${
            canSend ? 'bg-primary text-on-primary shadow active:scale-95' : 'bg-surface-container text-on-surface-variant/40 cursor-not-allowed'
          }`}
        >
          {t('chat.clarifySend')}
        </button>
        <button
          type="button"
          onClick={skip}
          disabled={disabled}
          className="text-xs sm:text-body-sm text-on-surface-variant hover:text-on-surface underline-offset-2 hover:underline disabled:opacity-40"
        >
          {t('chat.clarifySkip')}
        </button>
      </div>
    </div>
  )
}
