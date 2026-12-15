import { motion, useReducedMotion } from 'framer-motion'
import { useTranslation } from 'react-i18next'

// Each card describes something the system really does today.
const FEATURES = [
  { key: 'feature1', icon: 'translate' },
  { key: 'feature2', icon: 'health_and_safety' },
  { key: 'feature3', icon: 'menu_book' },
]

export default function FeatureGrid() {
  const { t } = useTranslation()
  const reduce = useReducedMotion()
  return (
    <section id="features" className="mx-auto max-w-6xl px-4 md:px-6 py-16 scroll-mt-20">
      <h2 className="font-headline-lg text-[26px] md:text-[34px] font-bold text-on-surface text-center">
        {t('welcome.features.title')}
      </h2>
      <div className="mt-10 grid gap-5 md:grid-cols-3">
        {FEATURES.map(({ key, icon }, i) => (
          <motion.article
            key={key}
            {...(reduce
              ? {}
              : { initial: { opacity: 0, y: 24 }, whileInView: { opacity: 1, y: 0 }, viewport: { once: true, margin: '-60px' },
                  transition: { duration: 0.5, delay: i * 0.08, ease: [0.22, 1, 0.36, 1] } })}
            className="rounded-2xl bg-surface-container-lowest dark:bg-surface-container border border-black/5 dark:border-white/10 p-6 shadow-soft hover:-translate-y-0.5 transition-transform"
          >
            <span className="w-11 h-11 rounded-xl bg-primary-container text-on-primary-container flex items-center justify-center">
              <span className="material-symbols-outlined" aria-hidden="true">{icon}</span>
            </span>
            <h3 className="mt-4 text-headline-sm text-on-surface">{t(`welcome.${key}.title`)}</h3>
            <p className="mt-2 text-body-md text-on-surface-variant">{t(`welcome.${key}.body`)}</p>
          </motion.article>
        ))}
      </div>
    </section>
  )
}
