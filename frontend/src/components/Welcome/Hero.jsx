import { Link } from 'react-router-dom'
import { motion, useReducedMotion } from 'framer-motion'
import { useTranslation } from 'react-i18next'

const EASE = [0.22, 1, 0.36, 1]

/** Fade-up used for every hero element; disabled when the user prefers reduced motion. */
function useFadeUp(delay = 0) {
  const reduce = useReducedMotion()
  return reduce
    ? {}
    : {
        initial: { opacity: 0, y: 18 },
        animate: { opacity: 1, y: 0 },
        transition: { duration: 0.6, delay, ease: EASE },
      }
}

/** A purely illustrative sample answer, labelled as such: it is NOT a live result. */
function ExampleCard() {
  const { t } = useTranslation()
  const reduce = useReducedMotion()
  return (
    <motion.div
      {...(reduce
        ? {}
        : { initial: { opacity: 0, scale: 0.96, y: 24 }, animate: { opacity: 1, scale: 1, y: 0 }, transition: { duration: 0.7, delay: 0.35, ease: EASE } })}
      className="relative w-full max-w-md rounded-2xl bg-surface-container-lowest dark:bg-surface-container shadow-soft-lg dark:shadow-soft-dark border border-black/5 dark:border-white/10 p-5"
    >
      <span className="absolute -top-3 left-5 rounded-full bg-tertiary-container text-on-tertiary-container text-label-sm px-3 py-1">
        {t('welcome.example.label')}
      </span>
      <div className="flex items-start gap-3 mt-2">
        <span className="material-symbols-outlined text-on-surface-variant mt-0.5" aria-hidden="true">chat_bubble</span>
        <p className="text-body-md text-on-surface">{t('welcome.example.query')}</p>
      </div>
      <div className="my-4 h-px bg-black/5 dark:bg-white/10" />
      <div className="flex items-center gap-2">
        <span className="inline-flex items-center gap-1.5 rounded-full bg-urgent/15 text-urgent text-label-md px-3 py-1">
          <span className="w-2 h-2 rounded-full bg-urgent" aria-hidden="true" />
          {t('welcome.example.level')}
        </span>
      </div>
      <p className="mt-3 text-body-sm text-on-surface-variant">{t('welcome.example.advice')}</p>
    </motion.div>
  )
}

export default function Hero() {
  const { t } = useTranslation()
  return (
    <section className="relative overflow-hidden">
      {/* soft animated colour fields behind the text (pure CSS, no layout cost) */}
      <div aria-hidden="true" className="pointer-events-none absolute inset-0 -z-10">
        <div className="absolute -top-24 -left-24 w-[28rem] h-[28rem] rounded-full bg-primary/20 blur-3xl motion-safe:animate-pulse" />
        <div className="absolute top-40 -right-24 w-[26rem] h-[26rem] rounded-full bg-tertiary/20 blur-3xl motion-safe:animate-pulse [animation-delay:1.2s]" />
      </div>

      <div className="mx-auto max-w-6xl px-4 md:px-6 pt-14 pb-20 md:pt-24 md:pb-28 grid gap-12 md:grid-cols-2 items-center">
        <div>
          <motion.span
            {...useFadeUp(0)}
            className="inline-flex items-center gap-2 rounded-full bg-primary-container text-on-primary-container text-label-md px-3.5 py-1.5"
          >
            <span className="material-symbols-outlined text-[16px]" aria-hidden="true">pediatrics</span>
            {t('welcome.hero.badge')}
          </motion.span>

          <motion.h1
            {...useFadeUp(0.08)}
            className="mt-5 font-headline-lg text-[34px] leading-[42px] md:text-[52px] md:leading-[60px] font-bold tracking-tight text-on-surface"
          >
            {t('welcome.hero.title')}
          </motion.h1>

          <motion.p {...useFadeUp(0.16)} className="mt-5 text-body-lg text-on-surface-variant max-w-xl">
            {t('welcome.hero.subtitle')}
          </motion.p>

          <motion.div {...useFadeUp(0.24)} className="mt-8 flex flex-wrap items-center gap-3">
            <Link
              to="/chat"
              className="inline-flex items-center gap-2 rounded-full bg-primary text-on-primary px-6 py-3 text-label-md hover:bg-primary-fixed-variant active:scale-[0.98] transition"
            >
              {t('welcome.hero.cta')}
              <span className="material-symbols-outlined text-[18px]" aria-hidden="true">arrow_forward</span>
            </Link>
            <a
              href="#features"
              className="inline-flex items-center rounded-full border border-outline-variant px-6 py-3 text-label-md text-on-surface hover:bg-surface-container transition-colors"
            >
              {t('welcome.hero.ctaSecondary')}
            </a>
          </motion.div>

          <motion.p {...useFadeUp(0.32)} className="mt-6 text-label-sm text-on-surface-variant max-w-md">
            {t('welcome.hero.note')}
          </motion.p>
        </div>

        <div className="flex justify-center md:justify-end">
          <ExampleCard />
        </div>
      </div>
    </section>
  )
}
