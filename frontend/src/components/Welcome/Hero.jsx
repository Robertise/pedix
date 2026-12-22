import { Link } from 'react-router-dom'
import { motion } from 'framer-motion'
import { useTranslation } from 'react-i18next'
import UrgencyBadge from '../Chat/UrgencyBadge'
import UrgencyScale from '../Chat/UrgencyScale'
import { SMOOTH_EASE } from './motionTokens'

/** A sample exchange built from the real chat components, labelled as an example: it is NOT a live result. */
function ExampleCard() {
  const { t } = useTranslation()
  return (
    <motion.figure
      initial={{ opacity: 0, y: 28, scale: 0.98 }}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      transition={{ duration: 0.95, delay: 0.22, ease: SMOOTH_EASE }}
      className="flex w-full flex-col gap-5 rounded-3xl border border-outline-variant bg-surface-container-lowest p-6 shadow-soft-lg sm:p-7"
    >
      <figcaption>
        <span className="rounded-full bg-surface-container px-3 py-1 text-label-sm text-on-surface-variant">{t('welcome.example.label')}</span>
      </figcaption>
      <p className="ml-auto max-w-[88%] rounded-2xl rounded-br-md bg-primary-container px-4 py-3 text-body-sm text-on-primary-container">
        {t('welcome.example.query')}
      </p>
      <div className="flex flex-col items-start gap-3">
        <UrgencyBadge level="urgent" size="lg" />
        <p className="text-body-md text-on-surface">{t('welcome.example.advice')}</p>
      </div>
      <div className="border-t border-outline-variant pt-5">
        <UrgencyScale current="urgent" compact animated spacious />
      </div>
    </motion.figure>
  )
}

export default function Hero() {
  const { t } = useTranslation()
  return (
    <section className="w-full bg-background">
      <div className="mx-auto grid w-full max-w-6xl items-center gap-12 px-4 py-20 md:grid-cols-[minmax(0,1fr)_minmax(0,33rem)] md:gap-14 md:px-6 md:py-28 lg:py-32">
        <div className="flex min-w-0 flex-col items-start gap-6">
          <motion.h1
            initial={{ opacity: 0, y: 24 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.9, ease: SMOOTH_EASE }}
            className="text-balance break-words text-[34px] font-semibold leading-[1.12] tracking-tight text-on-surface md:text-[56px]"
          >
            {t('welcome.hero.title')}
          </motion.h1>
          <motion.p
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.9, delay: 0.14, ease: SMOOTH_EASE }}
            className="max-w-[34rem] text-body-lg text-on-surface-variant"
          >
            {t('welcome.hero.subtitle')}
          </motion.p>
          <motion.div
            initial={{ opacity: 0, y: 18 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.9, delay: 0.26, ease: SMOOTH_EASE }}
            className="flex flex-wrap items-center gap-3 pt-1"
          >
            <Link
              to="/chat"
              className="inline-flex h-12 items-center gap-2 rounded-full bg-primary px-6 text-label-md text-on-primary transition-colors hover:bg-surface-tint focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
            >
              {t('welcome.hero.cta')}
              <span className="material-symbols-outlined text-[18px]" aria-hidden="true">arrow_forward</span>
            </Link>
            <a
              href="#how"
              className="inline-flex h-12 items-center rounded-full border border-outline-variant bg-surface px-6 text-label-md text-on-surface transition-colors hover:bg-surface-container-low focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
            >
              {t('welcome.hero.ctaSecondary')}
            </a>
          </motion.div>
        </div>
        <ExampleCard />
      </div>
    </section>
  )
}
