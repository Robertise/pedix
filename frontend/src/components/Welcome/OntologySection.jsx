import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { WelcomeShot } from './WelcomeShot'

/** Entry to the ontology explorer: says what it is, shows the real graph and gives a visible button. */
export default function OntologySection() {
  const { t } = useTranslation()
  return (
    <section id="ontology" className="mx-auto grid w-full max-w-6xl scroll-mt-20 items-center gap-12 border-t border-outline-variant px-4 py-16 md:grid-cols-2 md:gap-16 md:px-6 md:py-[60px]">
      <Link
        to="/ontology"
        aria-label={t('welcome.ontology.cta')}
        className="order-2 block rounded-2xl focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary md:order-1"
      >
        <WelcomeShot name="graph" alt={t('welcome.ontology.previewAlt')} width={1632} height={1224} />
      </Link>
      <div className="order-1 flex min-w-0 flex-col items-start gap-5 md:order-2">
        <h2 className="break-words text-headline-lg-mobile text-on-surface md:text-[44px] md:leading-[1.15] md:tracking-tight md:font-semibold">{t('welcome.ontology.title')}</h2>
        <p className="text-body-md text-on-surface-variant">{t('welcome.ontology.body')}</p>
        <Link
          to="/ontology"
          className="inline-flex items-center gap-2 rounded-xl bg-primary px-6 py-3 text-label-md text-on-primary transition-colors hover:bg-surface-tint focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
        >
          {t('welcome.ontology.cta')}
          <span className="material-symbols-outlined text-[18px]" aria-hidden="true">arrow_forward</span>
        </Link>
      </div>
    </section>
  )
}
