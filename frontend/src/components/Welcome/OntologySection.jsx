import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { WelcomeShot } from './WelcomeShot'
import { Reveal } from './ScrollMotion'
import OntologyAmbientBg from './OntologyAmbientBg'

/**
 * Spotlight dark band introducing the knowledge graph explorer.
 * Deep midnight-navy gradient with subtle pulsing constellation nodes echoes PedOnto itself.
 */
export default function OntologySection() {
  const { t } = useTranslation()
  return (
    <section
      id="ontology"
      className="relative w-full scroll-mt-16 overflow-hidden bg-[linear-gradient(145deg,#030b1a_0%,#06142c_52%,#0b2147_100%)] text-white"
    >
      <OntologyAmbientBg />
      <div className="relative mx-auto grid w-full max-w-6xl items-center gap-12 px-4 py-24 md:grid-cols-2 md:gap-16 md:px-6 md:py-28 lg:py-32">
        <Reveal delay={0.16} y={40} scale={0.97} className="order-2 md:order-1">
          <Link
            to="/ontology"
            aria-label={t('welcome.ontology.cta')}
            className="group block rounded-2xl p-1 ring-1 ring-white/15 transition-all duration-500 hover:-translate-y-1.5 hover:ring-sky-300/40 focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-white"
          >
            <WelcomeShot
              name="graph"
              forceTheme="dark"
              alt={t('welcome.ontology.previewAlt')}
              width={1632}
              height={1224}
              className="shadow-[0_28px_70px_-20px_rgba(0,0,0,0.65)]"
            />
          </Link>
        </Reveal>
        <Reveal delay={0.04} y={32} className="order-1 flex min-w-0 flex-col items-start gap-5 md:order-2">
          <h2 className="break-words text-headline-lg-mobile text-white md:text-[44px] md:font-semibold md:leading-[1.15] md:tracking-tight">
            {t('welcome.ontology.title')}
          </h2>
          <p className="text-body-md text-slate-300">{t('welcome.ontology.body')}</p>
          <Link
            to="/ontology"
            className="mt-1 inline-flex items-center gap-2 rounded-xl bg-white px-6 py-3 text-label-md font-semibold text-[#06142c] shadow-lg shadow-black/25 transition-colors hover:bg-blue-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-white"
          >
            {t('welcome.ontology.cta')}
            <span className="material-symbols-outlined text-[18px]" aria-hidden="true">arrow_forward</span>
          </Link>
        </Reveal>
      </div>
    </section>
  )
}
