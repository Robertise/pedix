import { useRef } from 'react'
import { Link } from 'react-router-dom'
import { MotionConfig } from 'framer-motion'
import { useTranslation } from 'react-i18next'
import WelcomeNav from '../components/Welcome/WelcomeNav'
import Hero from '../components/Welcome/Hero'
import FeatureGrid from '../components/Welcome/FeatureGrid'
import OntologySection from '../components/Welcome/OntologySection'
import McpSection from '../components/Welcome/McpSection'
import DemoSection from '../components/Welcome/DemoSection'
import { Reveal } from '../components/Welcome/ScrollMotion'

/**
 * Landing page at "/". The chat stays reachable directly at "/chat".
 * The page is its own scroll container because <html>/<body> are fixed for the chat layout.
 * Evaluation numbers are deliberately absent until the ablation run is clean.
 */
export default function WelcomePage() {
  const { t } = useTranslation()
  const scrollRef = useRef(null)

  return (
    <MotionConfig reducedMotion="user">
      <div
        ref={scrollRef}
        className="fixed inset-0 overflow-y-auto scroll-smooth bg-background font-body-md text-on-surface"
      >
        <WelcomeNav scrollRef={scrollRef} />
        <main>
          <Hero />
          <FeatureGrid />
          <OntologySection />
          <DemoSection />
          <McpSection />
          <section id="safety" className="w-full scroll-mt-16 bg-background">
            <div className="mx-auto w-full max-w-6xl px-4 py-20 md:px-6 md:py-28">
              <Reveal y={36} scale={0.98}>
                <div className="grid items-center gap-8 rounded-3xl border border-outline-variant/60 bg-accent-wash p-8 md:grid-cols-2 md:gap-16 md:p-16">
                  <h2 className="break-words text-headline-lg-mobile text-on-surface md:text-[44px] md:font-semibold md:leading-[1.15] md:tracking-tight">
                    {t('welcome.safety.title')}
                  </h2>
                  <div className="flex flex-col items-start gap-6">
                    <p className="text-body-lg text-on-surface-variant">{t('welcome.safety.body')}</p>
                    <Link
                      to="/chat"
                      className="inline-flex h-12 items-center gap-2 rounded-full bg-primary px-6 text-label-md text-on-primary transition-colors hover:bg-surface-tint focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
                    >
                      {t('welcome.hero.cta')}
                      <span className="material-symbols-outlined text-[18px]" aria-hidden="true">arrow_forward</span>
                    </Link>
                  </div>
                </div>
              </Reveal>
            </div>
          </section>
        </main>
        <footer className="flex flex-col items-center gap-2 border-t border-outline-variant bg-background px-4 py-8 text-center text-body-sm text-on-surface-variant">
          <p>{t('welcome.banner')}</p>
          <p>{t('welcome.footer.disclaimer')}</p>
        </footer>
      </div>
    </MotionConfig>
  )
}
