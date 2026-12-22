import { useId, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { AGE_UNITS, ANSWERS, composeReply, hasAnswer, isIncomplete, kindOf, structuredAnswers, toggleMulti, toggleNone } from './graphTrace'
import { BTN_GHOST, BTN_PRIMARY } from '../ui/classes'

const CHIP = 'inline-flex min-h-10 items-center gap-2 rounded-[20px] border px-4 py-2 text-left text-body-sm transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary disabled:cursor-not-allowed'
const FIELD = 'border border-outline-soft bg-surface-container-low text-body-sm text-on-surface placeholder:text-on-surface-variant focus:border-primary focus:ring-0 focus-visible:shadow-ring disabled:opacity-60'

/** One answer as a chip. A tick marks the chosen ones, so the choice never depends on colour alone. */
function Option({ role, active, disabled, onClick, children }) {
  return (
    <button
      type="button"
      role={role}
      aria-checked={active}
      disabled={disabled}
      onClick={onClick}
      className={`${CHIP} ${active
        ? 'border-primary bg-primary-container font-medium text-on-primary-container'
        : 'border-outline-soft bg-surface text-on-surface enabled:hover:border-primary enabled:hover:bg-accent-wash disabled:opacity-55'}`}
    >
      {active && (
        <svg viewBox="0 0 12 12" className="-ml-0.5 size-3.5 shrink-0" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d="M2.5 6.5 5 9l4.5-6" />
        </svg>
      )}
      {children}
    </button>
  )
}

/** Pick one. Tapping the selected option again clears it. */
function RadioRow({ labelId, options, value, disabled, onChange }) {
  return (
    <div role="radiogroup" aria-labelledby={labelId} className="flex flex-wrap gap-2">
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
    <div className="flex flex-col gap-2.5">
      <p className="text-label-sm font-normal leading-5 text-on-surface-variant">{t('chat.clarifyMultiHint')}</p>
      <div role="group" aria-labelledby={labelId} className="flex flex-wrap gap-2">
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
        <Option role="checkbox" active={Boolean(value?.none)} disabled={disabled} onClick={() => onChange(toggleNone(value))}>
          {item.none_label || t('chat.clarifyNone')}
        </Option>
      </div>
    </div>
  )
}

/** Exact age: a number plus its unit. No unit is preselected, because a wrong one would change the triage rules. */
function AgeField({ labelId, value, disabled, onChange }) {
  const { t } = useTranslation()
  const age = value || { value: '', unit: null }
  return (
    <div className="flex flex-wrap items-center gap-2">
      <input
        type="text"
        inputMode="decimal"
        maxLength={5}
        aria-labelledby={labelId}
        value={age.value}
        onChange={(e) => onChange({ ...age, value: e.target.value.replace(/[^\d.,]/g, '') })}
        disabled={disabled}
        placeholder={t('chat.clarifyAgePlaceholder')}
        className={`h-10 w-24 rounded-full px-3 text-center ${FIELD}`}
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
 *
 * Once `answered`, the card folds into one line, because the parent's reply right below repeats what was said.
 * `saved` and `onSave` keep half-filled answers while the parent looks at another page.
 */
export default function ClarificationCard({ items, disabled, answered = false, saved, onSave, onSubmit }) {
  const { t } = useTranslation()
  const uid = useId()
  const [answers, setAnswers] = useState(() => saved?.answers ?? items.map(() => null))
  const [freeText, setFreeText] = useState(saved?.note ?? '')
  const [unfolded, setUnfolded] = useState(false)
  const done = structuredAnswers(items, answers).length
  const canSend = !disabled && hasAnswer(items, answers, freeText) && !isIncomplete(items, answers)

  const optionsOf = (item) =>
    kindOf(item) === 'choice'
      ? (item.options || []).map((label) => ({ value: label, label }))
      : ANSWERS.map((value, k) => ({ value, label: item.options?.[k] || t(`chat.clarifyAnswer.${value}`) }))
  const pick = (i, value) => {
    const next = answers.map((a, j) => (j === i ? value : a))
    setAnswers(next)
    onSave?.({ answers: next, note: freeText })
  }
  const writeNote = (note) => {
    setFreeText(note)
    onSave?.({ answers, note })
  }
  const send = () => {
    if (!canSend) return
    const note = freeText.trim()
    const extra = { answers: structuredAnswers(items, answers), ...(note && { note }) }
    onSubmit(composeReply(items, answers, freeText, t), extra, composeReply(items, answers, freeText, t, { short: true }))
  }
  const skip = () => {
    if (!disabled) onSubmit(t('chat.clarifySkipMessage'), { answers: [] }, t('chat.clarifySkipMessage'))
  }

  const questions = (
    <ol className="flex flex-col gap-6">
      {items.map((item, i) => {
        const labelId = `${uid}-q${i}`
        const field = { labelId, value: answers[i], disabled: disabled || answered, onChange: (value) => pick(i, value) }
        return (
          <li key={item.id || i} className="flex flex-col gap-2.5">
            <p id={labelId} className="text-[15px] font-medium leading-snug text-on-surface">{item.question}</p>
            {kindOf(item) === 'age' ? <AgeField {...field} />
              : kindOf(item) === 'multi' ? <MultiField {...field} item={item} />
                : <RadioRow {...field} options={optionsOf(item)} />}
          </li>
        )
      })}
    </ol>
  )

  if (answered) {
    return (
      <section className="rounded-2xl border border-outline-variant bg-surface" data-testid="clarification-card" aria-label={t('chat.clarifyTitle')}>
        <button
          type="button"
          onClick={() => setUnfolded((open) => !open)}
          aria-expanded={unfolded}
          className="flex min-h-11 w-full items-center gap-2 rounded-2xl px-4 py-2 text-left text-body-sm text-on-surface-variant transition-colors hover:text-on-surface focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
        >
          <span className="material-symbols-outlined text-[18px] text-primary" aria-hidden="true">task_alt</span>
          <span className="flex-1">{t('chat.clarifyAnswered', { done, count: items.length })}</span>
          <span className={`material-symbols-outlined text-[20px] transition-transform ${unfolded ? 'rotate-180' : ''}`} aria-hidden="true">expand_more</span>
        </button>
        {unfolded && <div className="px-4 pb-4 pt-2">{questions}</div>}
      </section>
    )
  }

  return (
    <section
      className="flex flex-col gap-6 rounded-3xl border border-outline-variant bg-surface p-5 shadow-soft sm:p-6"
      data-testid="clarification-card"
      aria-label={t('chat.clarifyTitle')}
    >
      <header className="flex items-start gap-3">
        <div className="min-w-0 flex-1">
          <h3 className="text-[18px] font-semibold leading-snug text-on-surface">{t('chat.clarifyTitle')}</h3>
          <p className="mt-1 text-body-sm text-on-surface-variant">{t('chat.clarifyLead', { count: items.length })}</p>
        </div>
        <span
          className="shrink-0 rounded-full bg-surface-container px-3 py-1 text-label-sm font-normal tabular text-on-surface-variant"
          title={t('chat.clarifyAnswered', { done, count: items.length })}
        >
          {done}/{items.length}
        </span>
      </header>

      {questions}

      <div className="flex flex-col gap-2.5">
        <label htmlFor={`${uid}-note`} className="text-[15px] font-medium leading-snug text-on-surface">{t('chat.clarifyNoteLabel')}</label>
        <textarea
          id={`${uid}-note`}
          value={freeText}
          onChange={(e) => writeNote(e.target.value)}
          disabled={disabled}
          rows={2}
          placeholder={t('chat.clarifyPlaceholder')}
          className={`w-full resize-none rounded-[20px] px-4 py-2.5 ${FIELD}`}
        />
      </div>

      <div className="flex items-center gap-2">
        <button type="button" onClick={send} disabled={!canSend} className={BTN_PRIMARY}>{t('chat.clarifySend')}</button>
        <button type="button" onClick={skip} disabled={disabled} className={BTN_GHOST}>{t('chat.clarifySkip')}</button>
      </div>
    </section>
  )
}
