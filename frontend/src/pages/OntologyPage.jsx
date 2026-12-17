import { Link, useSearchParams } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import LanguageSwitcher from '../components/Layout/LanguageSwitcher'
import ThemeToggle from '../components/Layout/ThemeToggle'
import OntologyExplorer from '../components/Ontology/OntologyExplorer'

/** The ontology explorer at "/ontology": the knowledge graph behind every answer, open to anyone. */
export default function OntologyPage() {
  const { t } = useTranslation()
  const [params] = useSearchParams()
  return (
    <div className="fixed inset-0 flex flex-col bg-background text-on-surface font-body-md">
      <header className="flex items-center justify-between gap-3 px-4 md:px-6 py-3 border-b border-black/5 dark:border-white/5">
        <Link to="/" className="flex items-center gap-sm" aria-label="Pedix">
          <img src="/logo_light.png" alt="" className="w-8 h-8 object-contain dark:hidden block" />
          <img src="/logo_dark.png" alt="" className="w-8 h-8 object-contain hidden dark:block" />
          <span className="text-headline-md font-manrope-md font-bold text-primary dark:text-primary-fixed-dim leading-none">Pedix</span>
        </Link>
        <h1 className="hidden sm:block text-label-md text-on-surface-variant">{t('ontology.title')}</h1>
        <div className="flex items-center gap-xs sm:gap-sm">
          <LanguageSwitcher />
          <ThemeToggle />
          <Link to="/chat" className="text-label-sm sm:text-label-md bg-primary text-on-primary px-3.5 py-1.5 sm:px-5 sm:py-2.5 rounded-full hover:bg-primary-fixed-variant transition-colors">
            {t('welcome.nav.openChat')}
          </Link>
        </div>
      </header>
      <OntologyExplorer focus={params.get('focus') || undefined} />
    </div>
  )
}
