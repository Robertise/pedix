import { Link, useSearchParams } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import AppHeader, { Brand, HEADER_CTA } from '../components/Layout/AppHeader'
import LanguageSwitcher from '../components/Layout/LanguageSwitcher'
import ThemeToggle from '../components/Layout/ThemeToggle'
import { useChatStore } from '../store/chatStore'
import OntologyExplorer from '../components/Ontology/OntologyExplorer'

/** The ontology explorer at "/ontology": the knowledge graph behind every answer, open to anyone. */
export default function OntologyPage() {
  const { t } = useTranslation()
  const [params] = useSearchParams()
  const hasChat = useChatStore((s) => s.messages.length > 0)
  return (
    <div className="fixed inset-0 flex flex-col bg-background text-on-surface font-body-md">
      <AppHeader
        left={(
          <>
            <Brand to="/" />
            <h1 className="hidden truncate border-l border-outline-variant pl-3 font-body-md text-label-md font-normal text-on-surface-variant sm:block">{t('ontology.title')}</h1>
          </>
        )}
      >
        <LanguageSwitcher />
        <ThemeToggle />
        <Link to="/chat" className={HEADER_CTA}>
          {hasChat && <span className="material-symbols-outlined text-[18px]" aria-hidden="true">arrow_back</span>}
          {hasChat ? <><span className="max-sm:hidden">{t('ontology.backToChat')}</span><span className="sm:hidden">Chat</span></> : t('welcome.nav.openChat')}
        </Link>
      </AppHeader>
      <OntologyExplorer focus={params.get('focus') || undefined} />
    </div>
  )
}
