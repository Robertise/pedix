import { Link } from 'react-router-dom'
import { motion } from 'framer-motion'
import { useTranslation } from 'react-i18next'
import HeroExample from './HeroExample'
import { SMOOTH_EASE } from './motionTokens'

export default function Hero() {
  const { t } = useTranslation()
  return (
    <section className="w-full bg-background">
      <div className="mx-auto grid w-full max-w-6xl items-center gap-12 px-4 py-14 md:grid-cols-[minmax(0,1fr)_minmax(0,31rem)] md:gap-14 md:px-6 md:py-24">
        <div className="flex min-w-0 flex-col items-start gap-6">
          <motion.p
            initial={{ opacity: 0, y: 16 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.9, ease: SMOOTH_EASE }}
            className="inline-flex items-center gap-2 rounded-full bg-primary-container py-1.5 pl-3 pr-4 text-label-md text-on-primary-container"
          >
            <span className="material-symbols-outlined text-[18px]" aria-hidden="true">verified_user</span>
            {t('welcome.hero.basis')}
          </motion.p>
          <motion.h1
            initial={{ opacity: 0, y: 24 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.9, ease: SMOOTH_EASE }}
            className="text-balance break-words text-[38px] font-semibold leading-[1.08] tracking-tight text-on-surface lg:text-[60px]"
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
        <HeroExample />
      </div>
    </section>
  )
}
