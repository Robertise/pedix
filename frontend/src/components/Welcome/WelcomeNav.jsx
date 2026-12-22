import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import AppHeader, { Brand, HEADER_CTA, HEADER_LINK } from '../Layout/AppHeader'
import LanguageSwitcher from '../Layout/LanguageSwitcher'
import ThemeToggle from '../Layout/ThemeToggle'
import { ScrollProgressBar } from './ScrollMotion'

/** Top bar of the welcome page: logo, section anchors in page order, language, theme, and the chat CTA. */
export default function WelcomeNav({ scrollRef }) {
  const { t } = useTranslation()
  return (
    <AppHeader
      contained
      left={<Brand to="/" />}
      center={(
        <nav className="hidden items-center gap-1 lg:flex" aria-label={t('welcome.nav.sections')}>
          <a href="#how" className={HEADER_LINK}>{t('welcome.nav.features')}</a>
          <Link to="/ontology" className={HEADER_LINK}>{t('welcome.nav.ontology')}</Link>
          <a href="#demo" className={HEADER_LINK}>{t('welcome.nav.demo')}</a>
          <a href="#mcp" className={HEADER_LINK}>{t('welcome.nav.mcp')}</a>
          <a href="#safety" className={HEADER_LINK}>{t('welcome.nav.safety')}</a>
        </nav>
      )}
      after={scrollRef && <ScrollProgressBar containerRef={scrollRef} />}
    >
      <LanguageSwitcher />
      <ThemeToggle />
      <Link to="/chat" className={HEADER_CTA}>{t('welcome.nav.openChat')}</Link>
    </AppHeader>
  )
}
