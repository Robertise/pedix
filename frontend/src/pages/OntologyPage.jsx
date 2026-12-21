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
      <header className="flex h-14 shrink-0 items-center justify-between gap-3 border-b border-outline-variant bg-background px-4 md:px-6">
        <Link to="/" className="flex items-center gap-2.5 rounded-lg focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary" aria-label="Pedix">
          <img src="/logo_light.png" alt="" width="32" height="32" className="block size-8 object-contain dark:hidden" />
          <img src="/logo_dark.png" alt="" width="32" height="32" className="hidden size-8 object-contain dark:block" />
          <span className="text-headline-sm leading-none text-primary">Pedix</span>
        </Link>
        <h1 className="hidden text-label-md text-on-surface-variant sm:block">{t('ontology.title')}</h1>
        <div className="flex items-center gap-2">
          <LanguageSwitcher />
          <ThemeToggle />
          <Link to="/chat" className="whitespace-nowrap rounded-lg bg-primary px-3.5 py-2 text-label-md text-on-primary transition-colors hover:bg-surface-tint focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary">
            {t('welcome.nav.openChat')}
          </Link>
        </div>
      </header>
      <OntologyExplorer focus={params.get('focus') || undefined} />
    </div>
  )
}
