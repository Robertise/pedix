import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import LanguageSwitcher from '../Layout/LanguageSwitcher'
import ThemeToggle from '../Layout/ThemeToggle'

/** Top bar of the welcome page: logo, section anchors, language, theme, and the chat CTA. */
export default function WelcomeNav() {
  const { t } = useTranslation()
  return (
    <header className="sticky top-0 z-40 backdrop-blur-md bg-background/80 border-b border-black/5 dark:border-white/5">
      <div className="mx-auto max-w-6xl flex items-center justify-between gap-3 px-4 md:px-6 py-3">
        <Link to="/" className="flex items-center gap-sm" aria-label="Pedix">
          <img src="/logo_light.png" alt="" className="w-9 h-9 object-contain dark:hidden block" />
          <img src="/logo_dark.png" alt="" className="w-9 h-9 object-contain hidden dark:block" />
          <span className="text-headline-md font-manrope-md font-bold text-primary dark:text-primary-fixed-dim leading-none">
            Pedix
          </span>
        </Link>

        <nav className="hidden md:flex items-center gap-6 text-label-md text-on-surface-variant" aria-label="Sections">
          <a href="#features" className="hover:text-on-surface transition-colors">{t('welcome.nav.features')}</a>
          <a href="#safety" className="hover:text-on-surface transition-colors">{t('welcome.nav.safety')}</a>
          <Link to="/ontology" className="hover:text-on-surface transition-colors">{t('welcome.nav.ontology')}</Link>
          <a href="#mcp" className="hover:text-on-surface transition-colors">{t('welcome.nav.mcp')}</a>
        </nav>

        <div className="flex items-center gap-xs sm:gap-sm">
          <LanguageSwitcher />
          <ThemeToggle />
          <Link
            to="/chat"
            className="text-label-sm sm:text-label-md bg-primary text-on-primary px-3.5 py-1.5 sm:px-5 sm:py-2.5 rounded-full hover:bg-primary-fixed-variant transition-colors"
          >
            {t('welcome.nav.openChat')}
          </Link>
        </div>
      </div>
    </header>
  )
}
