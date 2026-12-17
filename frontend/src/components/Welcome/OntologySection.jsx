import { Link } from 'react-router-dom'
import { motion, useReducedMotion } from 'framer-motion'
import { useTranslation } from 'react-i18next'

/** Entry to the ontology explorer: says what it is and gives a visible button, so nobody has to guess the URL. */
export default function OntologySection() {
  const { t } = useTranslation()
  const reduce = useReducedMotion()
  return (
    <section id="ontology" className="mx-auto max-w-6xl px-4 md:px-6 pb-16 scroll-mt-20">
      <motion.div
        {...(reduce ? {} : { initial: { opacity: 0, y: 24 }, whileInView: { opacity: 1, y: 0 }, viewport: { once: true, margin: '-60px' }, transition: { duration: 0.5, ease: [0.22, 1, 0.36, 1] } })}
        className="rounded-3xl bg-surface-container-lowest dark:bg-surface-container border border-black/5 dark:border-white/10 shadow-soft p-6 md:p-10 grid gap-8 md:grid-cols-2 items-center"
      >
        <div>
          <span className="inline-flex items-center gap-2 rounded-full bg-tertiary-container text-on-tertiary-container text-label-md px-3.5 py-1.5">
            <span className="material-symbols-outlined text-[16px]" aria-hidden="true">hub</span>
            {t('welcome.ontology.badge')}
          </span>
          <h2 className="mt-4 font-headline-lg text-[24px] md:text-[30px] font-bold text-on-surface">{t('welcome.ontology.title')}</h2>
          <p className="mt-3 text-body-lg text-on-surface-variant">{t('welcome.ontology.body')}</p>
          <Link
            to="/ontology"
            className="mt-6 inline-flex items-center gap-2 rounded-full bg-primary text-on-primary px-6 py-3 text-label-md hover:bg-primary-fixed-variant active:scale-[0.98] transition"
          >
            {t('welcome.ontology.cta')}
            <span className="material-symbols-outlined text-[18px]" aria-hidden="true">arrow_forward</span>
          </Link>
        </div>
        <Link to="/ontology" aria-label={t('welcome.ontology.cta')} className="block">
          <svg viewBox="0 0 320 220" className="w-full h-auto" role="img" aria-label={t('welcome.ontology.previewAlt')}>
            {[[160, 110, 70, 40], [160, 110, 255, 60], [160, 110, 250, 170], [160, 110, 80, 175], [70, 40, 30, 90], [255, 60, 295, 30], [250, 170, 295, 195]].map(([x1, y1, x2, y2], i) => (
              <line key={i} x1={x1} y1={y1} x2={x2} y2={y2} stroke="currentColor" className="text-outline-variant" strokeWidth="1.5" />
            ))}
            <circle cx="160" cy="110" r="20" fill="#3b7dd8" />
            <circle cx="70" cy="40" r="12" fill="#e08a2e" /><circle cx="255" cy="60" r="12" fill="#8a63d2" />
            <circle cx="250" cy="170" r="12" fill="#d94b4b" /><circle cx="80" cy="175" r="12" fill="#2a9bb0" />
            <circle cx="30" cy="90" r="7" fill="#8d7b68" /><circle cx="295" cy="30" r="7" fill="#2a9bb0" /><circle cx="295" cy="195" r="7" fill="#c9a227" />
          </svg>
        </Link>
      </motion.div>
    </section>
  )
}
