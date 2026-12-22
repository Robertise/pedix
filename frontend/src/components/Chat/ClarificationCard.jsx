import { useId, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { AGE_UNITS, ANSWERS, composeReply, hasAnswer, isIncomplete, kindOf, structuredAnswers, toggleMulti, toggleNone } from './graphTrace'

/** One answer: a round mark for "pick one", a square one with a tick for "pick any". */
function Option({ role, active, disabled, onClick, children }) {
  const round = role === 'radio'
  return (
    <button
      type="button"
      role={role}
      aria-checked={active}
      disabled={disabled}
      onClick={onClick}
      className="group inline-flex min-h-8 items-center gap-2 rounded-lg text-left text-body-sm text-on-surface transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary disabled:cursor-not-allowed disabled:opacity-50"
    >
      <span
        aria-hidden="true"
        className={`flex size-[18px] shrink-0 items-center justify-center border transition-colors ${round ? 'rounded-full' : 'rounded-[5px]'} ${
          active ? 'border-primary' : 'border-outline group-hover:border-primary'
        } ${active && !round ? 'bg-primary text-on-primary' : ''}`}
      >
        {round ? (
          <span className={`size-2.5 rounded-full bg-primary transition-opacity ${active ? 'opacity-100' : 'opacity-0'}`} />
        ) : (
          active && (
            <svg viewBox="0 0 12 12" className="size-3" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M2.5 6.5 5 9l4.5-6" />
            </svg>
          )
        )}
      </span>
      {children}
    </button>
  )
}

/** One row of radio buttons. Tapping the selected option again clears it. */
function RadioRow({ labelId, options, value, disabled, onChange }) {
  return (
    <div role="radiogroup" aria-labelledby={labelId} className="flex flex-wrap gap-x-5 gap-y-1.5">
      {options.map((option) => {
        const active = value === option.value
        return (
          <Option key={option.value} role="radio" active={active} disabled={disabled} onClick={() => onChange(active ? null : option.value)}>
            {option.label}
          </Option>
        )
      })}
    </div>
  )
}

/** Tick any number of signs, or "none of these". A sign left unticked stays unknown, and the hint says so. */
function MultiField({ labelId, item, value, disabled, onChange }) {
  const { t } = useTranslation()
  return (
    <div className="flex flex-col gap-1.5">
      <p className="text-label-sm font-normal text-on-surface-variant">{t('chat.clarifyMultiHint')}</p>
      <div role="group" aria-labelledby={labelId} className="flex flex-col items-start gap-1">
        {(item.options || []).map((option) => (
          <Option
            key={option.id}
            role="checkbox"
            active={Boolean(value?.ids.includes(option.id))}
            disabled={disabled}
            onClick={() => onChange(toggleMulti(value, option.id))}
          >
            <span className="first-letter:uppercase">{option.label}</span>
          </Option>
        ))}
        <div className="mt-1 w-full border-t border-outline-variant pt-1.5">
          <Option role="checkbox" active={Boolean(value?.none)} disabled={disabled} onClick={() => onChange(toggleNone(value))}>
            {item.none_label || t('chat.clarifyNone')}
          </Option>
        </div>
      </div>
    </div>
  )
}

/** Exact age: a number plus its unit. No unit is preselected, because a wrong one would change the triage rules. */
function AgeField({ labelId, value, disabled, onChange }) {
  const { t } = useTranslation()
  const age = value || { value: '', unit: null }
  return (
    <div className="flex flex-wrap items-center gap-x-5 gap-y-2">
      <input
        type="text"
        inputMode="decimal"
        maxLength={5}
        aria-labelledby={labelId}
        value={age.value}
        onChange={(e) => onChange({ ...age, value: e.target.value.replace(/[^\d.,]/g, '') })}
        disabled={disabled}
        placeholder={t('chat.clarifyAgePlaceholder')}
        className="w-20 rounded-xl border border-outline bg-surface px-3 py-2 text-body-sm text-on-surface placeholder:text-on-surface-variant/70 focus:border-primary focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-primary disabled:opacity-50"
      />
      <RadioRow
        labelId={labelId}
        options={AGE_UNITS.map((unit) => ({ value: unit, label: t(`chat.clarifyAgeUnit.${unit}`) }))}
        value={age.unit}
        disabled={disabled}
        onChange={(unit) => onChange({ ...age, unit })}
      />
    </div>
  )
}

/**
 * Follow-up questions from the assistant, plus one optional note. Each item is drawn by its kind:
 *   yes_no (default)  Yes / No / Not sure
 *   choice            pick one of `item.options`
 *   age               a number and a unit
 *   multi             tick any of `item.options` ({id, label}), or "none of these"
 * None of the questions is required: whatever stays unanswered is "unknown"
 * for the rule engine, and the answers only serve as extra reference. Nothing is sent until the parent presses
 * Send (or Skip), so a mis-tap never fires a reply.
 *
 * onSubmit(text, { answers, note }, shortText): readable sentences, the same answers as data (plus the typed note,
 * when there is one), and the shorter wording for the parent's own chat bubble.
 */
export default function ClarificationCard({ items, disabled, onSubmit }) {
  const { t } = useTranslation()
  const uid = useId()
  const [answers, setAnswers] = useState(() => items.map(() => null))
  const [freeText, setFreeText] = useState('')
  const canSend = !disabled && hasAnswer(items, answers, freeText) && !isIncomplete(items, answers)

  const optionsOf = (item) =>
    kindOf(item) === 'choice'
      ? (item.options || []).map((label) => ({ value: label, label }))
      : ANSWERS.map((value, k) => ({ value, label: item.options?.[k] || t(`chat.clarifyAnswer.${value}`) }))
  const pick = (i, value) => setAnswers((prev) => prev.map((a, j) => (j === i ? value : a)))
  const send = () => {
    if (!canSend) return
    const note = freeText.trim()
    const extra = { answers: structuredAnswers(items, answers), ...(note && { note }) }
    onSubmit(composeReply(items, answers, freeText, t), extra, composeReply(items, answers, freeText, t, { short: true }))
  }
  const skip = () => {
    if (!disabled) onSubmit(t('chat.clarifySkipMessage'), { answers: [] }, t('chat.clarifySkipMessage'))
  }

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

      <div className="flex max-h-[52vh] flex-col gap-4 overflow-y-auto px-4 py-4">
        <p className="text-body-sm text-on-surface-variant">{t('chat.clarifyLead', { count: items.length })}</p>

        <ol className="flex flex-col gap-4">
          {items.map((item, i) => {
            const labelId = `${uid}-q${i}`
            return (
              <li key={item.id || i} className="flex flex-col gap-2">
                <p id={labelId} className="text-body-sm font-semibold text-on-surface">
                  {items.length > 1 && `${i + 1}. `}{item.question}
                </p>
                {kindOf(item) === 'age' ? (
                  <AgeField labelId={labelId} value={answers[i]} disabled={disabled} onChange={(value) => pick(i, value)} />
                ) : kindOf(item) === 'multi' ? (
                  <MultiField labelId={labelId} item={item} value={answers[i]} disabled={disabled} onChange={(value) => pick(i, value)} />
                ) : (
                  <RadioRow labelId={labelId} options={optionsOf(item)} value={answers[i]} disabled={disabled} onChange={(value) => pick(i, value)} />
                )}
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
            rows={2}
            placeholder={t('chat.clarifyPlaceholder')}
            className="w-full resize-none rounded-xl border border-outline bg-surface px-3 py-2.5 text-body-sm text-on-surface placeholder:text-on-surface-variant/70 focus:border-primary focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-primary disabled:opacity-50"
          />
        </div>
      </div>

      {/* Outside the scroll area, so Send stays visible under a long list of questions. */}
      <div className="flex items-center gap-4 border-t border-outline-variant px-4 py-3">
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

      <footer className="border-t border-outline-variant bg-surface-container-low px-4 py-2.5">
        <p className="flex items-start gap-2 text-label-sm text-on-surface-variant">
          <span className="material-symbols-outlined text-[16px] leading-4" aria-hidden="true">info</span>
          {t('chat.demoNote')}
        </p>
      </footer>
    </section>
  )
}
