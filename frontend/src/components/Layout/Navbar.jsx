import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { AnimatePresence, motion } from 'framer-motion'
import { useTranslation } from 'react-i18next'
import { useAuthStore } from '../../store/authStore'
import { useAppStore } from '../../store/appStore'
import ProfileSelector from '../Profiles/ProfileSelector'
import AppHeader, { Brand, HEADER_CTA, HEADER_LINK, HEADER_ROUND } from './AppHeader'
import ThemeToggle from './ThemeToggle'
import LanguageSwitcher from './LanguageSwitcher'
import ReasoningTrace from '../Chat/ReasoningTrace'
import { useThemeStore } from '../../store/themeStore'

/** Secondary destinations: an icon on medium screens, a text link once there is room for the words. */
const ICON_LINK = `${HEADER_ROUND} hidden md:inline-flex xl:hidden`
const TEXT_LINK = `${HEADER_LINK} hidden xl:inline-flex`
const MENU_ITEM = 'flex w-full items-center gap-2.5 rounded-xl px-3 py-2.5 text-left text-body-sm text-on-surface transition-colors hover:bg-surface-container focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-primary'

export default function Navbar({ activeTrace: propsTrace, isStreaming: propsStreaming }) {
  const { t } = useTranslation()
  const { user, logout } = useAuthStore()
  const { setShowAuthModal, triggerChatReset, activeTrace: storeTrace, isStreaming: storeStreaming } = useAppStore()
  const activeTrace = propsTrace ?? storeTrace
  const isStreaming = propsStreaming ?? storeStreaming
  const { theme, toggleTheme } = useThemeStore()
  const [isMobileDrawerOpen, setIsMobileDrawerOpen] = useState(false)
  const [menuOpen, setMenuOpen] = useState(false)
  const menuRef = useRef(null)

  // The account menu opens on tap (not hover) so it works on touch screens, and closes on outside tap or Escape.
  useEffect(() => {
    if (!menuOpen) return undefined
    const onDown = (e) => { if (menuRef.current && !menuRef.current.contains(e.target)) setMenuOpen(false) }
    const onKey = (e) => { if (e.key === 'Escape') setMenuOpen(false) }
    document.addEventListener('mousedown', onDown)
    document.addEventListener('keydown', onKey)
    return () => { document.removeEventListener('mousedown', onDown); document.removeEventListener('keydown', onKey) }
  }, [menuOpen])

  return (
    <>
      <AppHeader
        left={(
          <>
            <button
              type="button"
              onClick={() => setIsMobileDrawerOpen(true)}
              className={`${HEADER_ROUND} md:hidden`}
              title={t('nav.openMenu')}
              aria-label={t('nav.openMenu')}
            >
              <span className="material-symbols-outlined text-[20px]" aria-hidden="true">menu</span>
            </button>
            <Brand
              to="/chat"
              onClick={() => triggerChatReset()}
              className="hidden md:flex"
              note={<span className="hidden truncate text-label-sm font-normal text-on-surface-variant min-[1400px]:block">{t('app.tagline')}</span>}
            />
          </>
        )}
        center={<ProfileSelector />}
      >
        <Link
          to="/chat"
          onClick={() => triggerChatReset()}
          title={t('nav.newChat')}
          aria-label={t('nav.newChat')}
          className="hidden h-10 items-center gap-2 whitespace-nowrap rounded-full bg-primary-container px-3 text-label-md text-on-primary-container transition-[filter] hover:brightness-95 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary dark:hover:brightness-110 md:inline-flex xl:px-4"
        >
          <span className="material-symbols-outlined text-[20px]" aria-hidden="true">add_comment</span>
          <span className="hidden xl:inline">{t('nav.newChat')}</span>
        </Link>
        <Link to="/ontology" title={t('nav.ontology')} aria-label={t('nav.ontology')} className={ICON_LINK}>
          <span className="material-symbols-outlined text-[20px]" aria-hidden="true">hub</span>
        </Link>
        <Link to="/ontology" className={TEXT_LINK}>{t('nav.ontology')}</Link>
        <Link to="/" title={t('nav.home')} aria-label={t('nav.home')} className={ICON_LINK}>
          <span className="material-symbols-outlined text-[20px]" aria-hidden="true">home</span>
        </Link>
        <Link to="/" className={TEXT_LINK}>{t('nav.home')}</Link>
        <LanguageSwitcher />
        <span className="hidden md:block"><ThemeToggle /></span>

          {user ? (
            <div className="relative" ref={menuRef}>
              <button
                type="button"
                onClick={() => setMenuOpen((o) => !o)}
                aria-haspopup="menu"
                aria-expanded={menuOpen}
                aria-label={t('nav.account')}
                className="flex size-[38px] items-center justify-center rounded-full bg-primary text-label-md font-semibold text-on-primary transition-colors hover:bg-surface-tint focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
              >
                {user.email ? user.email.charAt(0).toUpperCase() : 'U'}
              </button>
              {menuOpen && (
                <div role="menu" className="absolute top-full right-0 mt-2 flex w-60 flex-col rounded-2xl border border-outline-variant bg-surface p-1.5 shadow-soft-lg z-50">
                  <span className="mb-1 truncate border-b border-outline-variant px-3 pb-2.5 pt-1.5 text-label-sm font-normal text-on-surface-variant">{user.email}</span>
                  <Link to="/profiles" role="menuitem" onClick={() => setMenuOpen(false)} className={MENU_ITEM}>{t('nav.childProfiles')}</Link>
                  {useAuthStore.getState().isAdmin() && (
                    <Link to="/analytics" role="menuitem" onClick={() => setMenuOpen(false)} className={MENU_ITEM}>{t('nav.systemAnalytics')}</Link>
                  )}
                  <button type="button" role="menuitem" onClick={logout} className={`${MENU_ITEM} text-error hover:bg-error-container`}>
                    {t('nav.signOut')}
                  </button>
                </div>
              )}
            </div>
          ) : (
            <button
              type="button"
              onClick={() => setShowAuthModal(true)}
              className={HEADER_CTA}
            >
              {t('nav.logIn')}
            </button>
          )}
      </AppHeader>

      {/* Mobile slide-over: the menu and the reasoning trace (on desktop the trace is always open beside the chat) */}
      <AnimatePresence>
        {isMobileDrawerOpen && (
          <>
            <motion.div
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              onClick={() => setIsMobileDrawerOpen(false)}
              className="fixed inset-0 scrim z-50 md:hidden"
            />
            <motion.div
              initial={{ x: '-100%' }}
              animate={{ x: 0 }}
              exit={{ x: '-100%' }}
              transition={{ type: 'tween', ease: [0.16, 1, 0.3, 1], duration: 0.28 }}
              className="fixed inset-y-0 left-0 w-[88vw] max-w-sm bg-surface z-50 md:hidden shadow-soft-lg flex flex-col overflow-hidden"
            >
              <div className="px-4 h-16 border-b border-outline-variant flex items-center justify-between shrink-0">
                <Brand to="/chat" onClick={() => { triggerChatReset(); setIsMobileDrawerOpen(false) }} />
                <button
                  type="button"
                  onClick={() => setIsMobileDrawerOpen(false)}
                  aria-label={t('trace.close')}
                  className={HEADER_ROUND}
                >
                  <span className="material-symbols-outlined text-[20px]" aria-hidden="true">close</span>
                </button>
              </div>

              <nav className="flex shrink-0 flex-col gap-0.5 border-b border-outline-variant p-2" aria-label={t('nav.openMenu')}>
                <Link to="/chat" onClick={() => { triggerChatReset(); setIsMobileDrawerOpen(false) }} className={MENU_ITEM}>
                  <span className="material-symbols-outlined text-[20px] text-primary" aria-hidden="true">add_comment</span>{t('nav.newChat')}
                </Link>
                <Link to="/ontology" onClick={() => setIsMobileDrawerOpen(false)} className={MENU_ITEM}>
                  <span className="material-symbols-outlined text-[20px] text-primary" aria-hidden="true">hub</span>{t('nav.ontology')}
                </Link>
                <Link to="/" onClick={() => setIsMobileDrawerOpen(false)} className={MENU_ITEM}>
                  <span className="material-symbols-outlined text-[20px] text-primary" aria-hidden="true">home</span>{t('nav.home')}
                </Link>
                <button type="button" onClick={toggleTheme} className={MENU_ITEM}>
                  <span className="material-symbols-outlined text-[20px] text-primary" aria-hidden="true">{theme === 'dark' ? 'light_mode' : 'dark_mode'}</span>
                  {theme === 'dark' ? t('nav.lightMode') : t('nav.darkMode')}
                </button>
              </nav>

              <div className="flex-1 overflow-y-auto">
                <ReasoningTrace
                  trace={activeTrace}
                  isStreaming={isStreaming}
                  isOpen={true}
                  onToggle={() => setIsMobileDrawerOpen(false)}
                  isMobile={true}
                />
              </div>
            </motion.div>
          </>
        )}
      </AnimatePresence>
    </>
  )
}
