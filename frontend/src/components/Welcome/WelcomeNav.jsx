import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import LanguageSwitcher from '../Layout/LanguageSwitcher'
import ThemeToggle from '../Layout/ThemeToggle'
import { ScrollProgressBar } from './ScrollMotion'

const LINK = 'whitespace-nowrap rounded-md px-1 py-1 text-label-md text-on-surface-variant transition-colors hover:text-on-surface focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary'

/** Top bar of the welcome page: logo, section anchors, language, theme, and the chat CTA. */
export default function WelcomeNav({ scrollRef }) {
  const { t } = useTranslation()
  return (
    <header className="sticky top-0 z-40 border-b border-outline-variant/80 bg-background/85 backdrop-blur-md">
      <div className="mx-auto flex h-14 w-full max-w-6xl items-center justify-between gap-3 px-4 md:px-6">
        <Link to="/" className="flex items-center gap-2.5 rounded-lg focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary" aria-label="Pedix">
          <img src="/logo_light.png" alt="" width="32" height="32" className="block size-8 object-contain dark:hidden" />
          <img src="/logo_dark.png" alt="" width="32" height="32" className="hidden size-8 object-contain dark:block" />
          <span className="text-headline-sm leading-none text-primary">Pedix</span>
        </Link>

        <nav className="hidden items-center gap-6 lg:flex" aria-label="Sections">
          <a href="#how" className={LINK}>{t('welcome.nav.features')}</a>
          <a href="#safety" className={LINK}>{t('welcome.nav.safety')}</a>
          <Link to="/ontology" className={LINK}>{t('welcome.nav.ontology')}</Link>
          <a href="#mcp" className={LINK}>{t('welcome.nav.mcp')}</a>
        </nav>

        <div className="flex items-center gap-2">
          <LanguageSwitcher />
          <ThemeToggle />
          <Link
            to="/chat"
            className="whitespace-nowrap rounded-lg bg-primary px-3.5 py-2 text-label-md text-on-primary transition-colors hover:bg-surface-tint focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
          >
            {t('welcome.nav.openChat')}
          </Link>
        </div>
      </div>
      {scrollRef && <ScrollProgressBar containerRef={scrollRef} />}
    </header>
  )
}
