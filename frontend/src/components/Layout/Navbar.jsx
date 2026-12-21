import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { AnimatePresence, motion } from 'framer-motion'
import { useTranslation } from 'react-i18next'
import { useAuthStore } from '../../store/authStore'
import { useAppStore } from '../../store/appStore'
import ProfileSelector from '../Profiles/ProfileSelector'
import ThemeToggle from './ThemeToggle'
import LanguageSwitcher from './LanguageSwitcher'
import ReasoningTrace from '../Chat/ReasoningTrace'
import { useThemeStore } from '../../store/themeStore'

const ICON_LINK = 'hidden md:flex w-9 h-9 rounded-lg items-center justify-center text-on-surface-variant hover:bg-surface-container hover:text-on-surface transition-colors'
const MENU_ITEM = 'flex w-full items-center px-3 py-2 text-body-sm text-on-surface hover:bg-surface-container transition-colors text-left'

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
      <header className="bg-background sticky top-0 z-40 flex justify-between items-center px-3 md:px-5 h-14 w-full border-b border-outline-variant relative shrink-0">
        <div className="flex items-center gap-2 relative z-10">
          <button
            type="button"
            onClick={() => setIsMobileDrawerOpen(true)}
            className="md:hidden w-9 h-9 rounded-lg flex items-center justify-center text-on-surface hover:bg-surface-container transition-colors"
            title={t('nav.openMenu')}
            aria-label={t('nav.openMenu')}
          >
            <span className="material-symbols-outlined text-[22px]" aria-hidden="true">menu</span>
          </button>

          <Link to="/chat" onClick={() => triggerChatReset()} className="hidden md:flex items-center gap-2.5 rounded-lg">
            <img src="/logo_light.png" alt="" className="w-8 h-8 object-contain dark:hidden block" />
            <img src="/logo_dark.png" alt="" className="w-8 h-8 object-contain hidden dark:block" />
            <span className="text-headline-sm font-semibold text-on-surface leading-none">Pedix</span>
            <span className="hidden xl:block text-label-sm text-on-surface-variant border-l border-outline-variant pl-2.5">{t('app.tagline')}</span>
          </Link>
        </div>

        <div className="md:absolute md:left-1/2 md:-translate-x-1/2 flex items-center justify-center z-20">
          <ProfileSelector />
        </div>

        <div className="flex items-center gap-1 sm:gap-2 relative z-10">
          <button
            type="button"
            onClick={() => triggerChatReset()}
            title={t('nav.newChat')}
            aria-label={t('nav.newChat')}
            className={ICON_LINK}
          >
            <span className="material-symbols-outlined text-[20px]" aria-hidden="true">edit_square</span>
          </button>
          <LanguageSwitcher />
          <Link to="/ontology" title={t('nav.ontology')} aria-label={t('nav.ontology')} className={ICON_LINK}>
            <span className="material-symbols-outlined text-[20px]" aria-hidden="true">hub</span>
          </Link>
          <Link to="/" title={t('nav.home')} aria-label={t('nav.home')} className={ICON_LINK}>
            <span className="material-symbols-outlined text-[20px]" aria-hidden="true">home</span>
          </Link>
          <div className="hidden md:block">
            <ThemeToggle />
          </div>

          {user ? (
            <div className="relative" ref={menuRef}>
              <button
                type="button"
                onClick={() => setMenuOpen((o) => !o)}
                aria-haspopup="menu"
                aria-expanded={menuOpen}
                aria-label={t('nav.account')}
                className="w-8 h-8 rounded-full bg-primary-container text-on-primary-container flex items-center justify-center text-label-md font-semibold hover:bg-primary/20 transition-colors"
              >
                {user.email ? user.email.charAt(0).toUpperCase() : 'U'}
              </button>
              {menuOpen && (
                <div role="menu" className="absolute top-full right-0 mt-2 w-56 bg-surface border border-outline-variant rounded-xl shadow-soft-lg flex flex-col py-1.5 z-50">
                  <span className="px-3 py-2 text-label-sm text-on-surface-variant border-b border-outline-variant truncate">{user.email}</span>
                  <button type="button" onClick={toggleTheme} className={`md:hidden ${MENU_ITEM} justify-between`}>
                    <span>{t('nav.theme')}</span>
                    <span className="text-label-sm text-primary">{theme === 'dark' ? t('nav.dark') : t('nav.light')}</span>
                  </button>
                  <Link to="/profiles" role="menuitem" onClick={() => setMenuOpen(false)} className={MENU_ITEM}>{t('nav.childProfiles')}</Link>
                  {useAuthStore.getState().isAdmin() && (
                    <Link to="/analytics" role="menuitem" onClick={() => setMenuOpen(false)} className={MENU_ITEM}>{t('nav.systemAnalytics')}</Link>
                  )}
                  <button type="button" role="menuitem" onClick={logout} className={`${MENU_ITEM} text-error border-t border-outline-variant mt-1 pt-2.5`}>
                    {t('nav.signOut')}
                  </button>
                </div>
              )}
            </div>
          ) : (
            <button
              type="button"
              onClick={() => setShowAuthModal(true)}
              className="whitespace-nowrap rounded-lg bg-primary px-3.5 py-2 text-label-md text-on-primary transition-colors hover:bg-surface-tint focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
            >
              {t('nav.logIn')}
            </button>
          )}
        </div>
      </header>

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
              <div className="px-4 h-14 border-b border-outline-variant flex items-center justify-between shrink-0">
                <Link to="/chat" onClick={() => { triggerChatReset(); setIsMobileDrawerOpen(false); }} className="flex items-center gap-2">
                  <img src="/logo_light.png" alt="" className="w-7 h-7 object-contain dark:hidden block" />
                  <img src="/logo_dark.png" alt="" className="w-7 h-7 object-contain hidden dark:block" />
                  <span className="text-headline-sm font-semibold text-on-surface">Pedix</span>
                </Link>
                <button
                  type="button"
                  onClick={() => setIsMobileDrawerOpen(false)}
                  aria-label={t('trace.close')}
                  className="w-9 h-9 rounded-lg flex items-center justify-center text-on-surface-variant hover:bg-surface-container"
                >
                  <span className="material-symbols-outlined text-[20px]" aria-hidden="true">close</span>
                </button>
              </div>

              <nav className="grid grid-cols-2 border-b border-outline-variant shrink-0">
                <Link to="/ontology" onClick={() => setIsMobileDrawerOpen(false)} className="flex items-center gap-2 px-4 py-3 text-label-md text-on-surface hover:bg-surface-container">
                  <span className="material-symbols-outlined text-[18px]" aria-hidden="true">hub</span>{t('nav.ontology')}
                </Link>
                <Link to="/" onClick={() => setIsMobileDrawerOpen(false)} className="flex items-center gap-2 px-4 py-3 text-label-md text-on-surface hover:bg-surface-container border-l border-outline-variant">
                  <span className="material-symbols-outlined text-[18px]" aria-hidden="true">home</span>{t('nav.home')}
                </Link>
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
