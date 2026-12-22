import { useEffect, useState } from 'react'
import { motion, useReducedMotion } from 'framer-motion'
import { useTranslation } from 'react-i18next'
import { URGENCY_LEVELS, URGENCY_STYLE } from './urgency'

const SWEEP_EASE = [0.22, 1, 0.36, 1]
const LEVEL_CSS_VAR = {
  self_care: '--color-self-care',
  routine: '--color-routine',
  soon: '--color-soon',
  urgent: '--color-urgent',
  emergency: '--color-emergency',
}

/**
 * The five levels of care as one scale, calm on the left and urgent on the right.
 * `current` marks the level an answer landed on; without it the scale is just the legend.
 * `animated` sweeps a smooth highlight along the bars only (from self-care to emergency).
 * `spacious` gives the bars and labels extra room for showcase cards.
 */
export default function UrgencyScale({
  current = null,
  compact = false,
  animated = false,
  spacious = false,
}) {
  const { t } = useTranslation()
  const reduceMotion = useReducedMotion()
  const shouldAnimate = animated && !reduceMotion

  // -1 means every bar starts pale before the highlight glides across 0 -> 4.
  const [step, setStep] = useState(-1)

  useEffect(() => {
    if (!shouldAnimate) return undefined
    const delay = step === -1 ? 700 : step === URGENCY_LEVELS.length - 1 ? 1500 : 950
    const timer = window.setTimeout(() => {
      setStep((prev) => (prev >= URGENCY_LEVELS.length - 1 ? -1 : prev + 1))
    }, delay)
    return () => window.clearTimeout(timer)
  }, [shouldAnimate, step])

  const activeIndex = shouldAnimate ? step : -1

  return (
    <ol
      className={spacious ? 'grid grid-cols-5 gap-2.5 sm:gap-3.5' : 'grid grid-cols-5 gap-1.5 sm:gap-2'}
      aria-label={t('welcome.scale.title')}
    >
      {URGENCY_LEVELS.map((level, i) => {
        const style = URGENCY_STYLE[level]
        const semanticActive = current === level
        const visualActive = shouldAnimate ? i === activeIndex : semanticActive
        const visualPassed = shouldAnimate && activeIndex > i

        const barOpacity = shouldAnimate
          ? (visualActive ? 1 : visualPassed ? 0.5 : 0.16)
          : (current && !semanticActive ? 0.25 : 1)

        const barScaleY = shouldAnimate ? (visualActive ? 1.35 : visualPassed ? 1 : 0.85) : 1
        const glowColor = `color-mix(in oklab, var(${LEVEL_CSS_VAR[level]}) 52%, transparent)`

        return (
          <li
            key={level}
            className={
              spacious
                ? 'flex flex-col items-center gap-3 py-1 text-center'
                : 'flex flex-col gap-1.5'
            }
            aria-current={semanticActive ? 'true' : undefined}
          >
            <motion.span
              aria-hidden="true"
              initial={false}
              animate={{
                opacity: barOpacity,
                scaleY: barScaleY,
                boxShadow: shouldAnimate && visualActive ? `0 0 0px 0px ${glowColor}` : '0 0 0px 0px transparent',
              }}
              transition={{ duration: 0.55, ease: SWEEP_EASE }}
              className={`w-full rounded-full ${spacious ? 'h-1.5' : 'h-1.5'} ${style.dot}`}
            />
            <span
              className={`transition-colors duration-500 ${
                spacious
                  ? `min-h-[2.4em] text-balance text-[11.5px] leading-[1.35] sm:text-[13px] ${
                      visualActive
                        ? 'font-semibold text-on-surface'
                        : visualPassed
                          ? 'font-medium text-on-surface-variant'
                          : 'font-normal text-on-surface-variant/65'
                    }`
                  : `text-[11px] leading-tight min-[430px]:text-label-sm min-[430px]:leading-tight ${visualActive ? 'font-semibold text-on-surface' : 'text-on-surface-variant'}`
              }`}
            >
              {t(`urgency.${level}`)}
            </span>
            {!compact && (
              <span className="hidden sm:block text-[12px] leading-snug text-on-surface-variant/80">{t(`urgencyHint.${level}`)}</span>
            )}
            <span className="sr-only">{i + 1} / 5</span>
          </li>
        )
      })}
    </ol>
  )
}
