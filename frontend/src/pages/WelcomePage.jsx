import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import WelcomeNav from '../components/Welcome/WelcomeNav'
import Hero from '../components/Welcome/Hero'
import FeatureGrid from '../components/Welcome/FeatureGrid'
import OntologySection from '../components/Welcome/OntologySection'
import McpSection from '../components/Welcome/McpSection'

/**
 * Landing page at "/". The chat stays reachable directly at "/chat".
 * The page is its own scroll container because <html>/<body> are fixed for the chat layout.
 * Sections added later (MCP, demo video, evaluation numbers) go between FeatureGrid and the footer.
 */
export default function WelcomePage() {
  const { t } = useTranslation()
  return (
    <div className="fixed inset-0 overflow-y-auto bg-background text-on-surface font-body-md">
      <WelcomeNav />
      <main>
        <Hero />
        <FeatureGrid />
        <OntologySection />
        <McpSection />
        <section id="safety" className="mx-auto max-w-3xl px-4 md:px-6 pb-20 scroll-mt-20 text-center">
          <h2 className="font-headline-lg text-[24px] md:text-[30px] font-bold text-on-surface">{t('welcome.safety.title')}</h2>
          <p className="mt-3 text-body-lg text-on-surface-variant">{t('welcome.safety.body')}</p>
          <Link
            to="/chat"
            className="mt-8 inline-flex items-center gap-2 rounded-full bg-primary text-on-primary px-7 py-3 text-label-md hover:bg-primary-fixed-variant active:scale-[0.98] transition"
          >
            {t('welcome.hero.cta')}
          </Link>
        </section>
      </main>
      <footer className="border-t border-black/5 dark:border-white/5 py-8 px-4 text-center text-label-sm text-on-surface-variant">
        {t('welcome.footer.disclaimer')}
      </footer>
    </div>
  )
}
