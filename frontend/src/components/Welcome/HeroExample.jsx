import { useEffect, useState } from 'react'
import { motion, useReducedMotion } from 'framer-motion'
import { useTranslation } from 'react-i18next'
import StatusRing from '../Chat/StatusRing'
import UrgencyBadge from '../Chat/UrgencyBadge'
import UrgencyScale from '../Chat/UrgencyScale'
import { SMOOTH_EASE } from './motionTokens'

// What the card shows, and how long after the step before: the question, the facts found in it, the level, the level on the scale.
const STEP_AFTER_MS = [0, 1000, 2400, 700]
const LAST = STEP_AFTER_MS.length - 1

const rise = (shown, delay = 0) => ({
  initial: false,
  animate: { opacity: shown ? 1 : 0, y: shown ? 0 : 12 },
  transition: { duration: shown ? 0.55 : 0, ease: SMOOTH_EASE, delay: shown ? delay : 0 },
})

/**
 * A sample exchange that plays once, from the question to the level of care, and can be played again.
 * It is labelled as an example: NOT a live result. The level is the one the ontology gives this case
 * (rule_pedix_d2c_fever_under_3_months); keep the two in step when the wording changes.
 */
export default function HeroExample() {
  const { t } = useTranslation()
  const calm = useReducedMotion()
  const [played, setPlayed] = useState(0)
  const step = calm ? LAST : played

  useEffect(() => {
    if (calm || played >= LAST) return undefined
    const timer = setTimeout(() => setPlayed(played + 1), STEP_AFTER_MS[played + 1])
    return () => clearTimeout(timer)
  }, [calm, played])

  const settled = step >= 2
  return (
    <motion.figure
      initial={{ opacity: 0, y: 28, scale: 0.98 }}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      transition={{ duration: 0.95, delay: 0.15, ease: SMOOTH_EASE }}
      className="flex w-full flex-col gap-5 rounded-[30px] border border-outline-variant bg-surface p-5 shadow-soft-lg sm:p-7"
    >
      <figcaption className="flex items-center gap-3">
        <StatusRing working={!settled} level={settled ? 'urgent' : null} size={40} />
        <span className="flex min-w-0 flex-col">
          <span className="text-label-md font-semibold text-on-surface">Pedix</span>
          <span className="text-body-sm leading-snug text-on-surface-variant">{settled ? t('welcome.example.done') : t('welcome.example.working')}</span>
        </span>
        <span className="ml-auto shrink-0 whitespace-nowrap rounded-full bg-surface-container px-3 py-1 text-label-sm font-normal text-on-surface-variant">{t('welcome.example.label')}</span>
        {!calm && (
          <button
            type="button"
            onClick={() => setPlayed(0)}
            disabled={step < LAST}
            aria-label={t('welcome.example.replay')}
            title={t('welcome.example.replay')}
            className="flex size-[38px] shrink-0 items-center justify-center rounded-full border border-outline-variant text-on-surface-variant transition-colors hover:bg-surface-container hover:text-on-surface focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary disabled:opacity-40"
          >
            <span className="material-symbols-outlined text-[19px]" aria-hidden="true">replay</span>
          </button>
        )}
      </figcaption>

      <p className="ml-auto max-w-[88%] rounded-3xl rounded-br-md bg-primary-container px-5 py-3 text-body-md text-on-primary-container">
        {t('welcome.example.query')}
      </p>

      {/* Both states share one cell, so the card keeps its height while it plays */}
      <div className="grid">
        <ul className="col-start-1 row-start-1 flex flex-wrap content-start gap-2" aria-hidden={settled}>
          {[t('welcome.example.fact1'), t('welcome.example.fact2')].map((fact, i) => (
            <motion.li key={i} {...rise(step === 1, i * 0.35)} className="inline-flex h-9 items-center gap-1.5 rounded-full border border-outline-variant bg-surface px-3.5 text-body-sm text-on-surface">
              <span className="material-symbols-outlined text-[17px] text-primary" aria-hidden="true">check</span>{fact}
            </motion.li>
          ))}
        </ul>
        <motion.div {...rise(settled)} className="col-start-1 row-start-1 flex flex-col items-start gap-2.5">
          <UrgencyBadge level="urgent" size="lg" />
          <p className="font-headline-sm text-[21px] font-semibold leading-snug tracking-tight text-on-surface">{t('welcome.example.advice')}</p>
          <p className="text-body-sm text-on-surface-variant">{t('welcome.example.why')}</p>
        </motion.div>
      </div>

      <div className="border-t border-outline-variant pt-5">
        <UrgencyScale current={step >= LAST ? 'urgent' : null} />
      </div>
    </motion.figure>
  )
}
