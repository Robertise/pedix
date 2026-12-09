import i18n from 'i18next'
import { initReactI18next } from 'react-i18next'
import en from './locales/en.json'
import vi from './locales/vi.json'

export const SUPPORTED_LANGS = ['en', 'vi']
const STORAGE_KEY = 'pedix-lang'

/** Saved choice first, then the browser language, then English. */
export function detectInitialLang() {
  try {
    const saved = localStorage.getItem(STORAGE_KEY)
    if (SUPPORTED_LANGS.includes(saved)) return saved
  } catch { /* storage unavailable */ }
  const nav = (typeof navigator !== 'undefined' && navigator.language) || 'en'
  return nav.toLowerCase().startsWith('vi') ? 'vi' : 'en'
}

/** Language code sent to the backend as `lang` ("en" | "vi"). */
export function currentLang() {
  return SUPPORTED_LANGS.includes(i18n.language) ? i18n.language : 'en'
}

export function setLang(lang) {
  if (!SUPPORTED_LANGS.includes(lang)) return
  i18n.changeLanguage(lang)
}

i18n.use(initReactI18next).init({
  resources: { en: { translation: en }, vi: { translation: vi } },
  lng: detectInitialLang(),
  fallbackLng: 'en',
  interpolation: { escapeValue: false }, // React already escapes
})

// Keep <html lang>, the saved choice and document title in sync.
function syncDocument(lang) {
  document.documentElement.lang = lang
  document.title = i18n.t('app.title')
  try { localStorage.setItem(STORAGE_KEY, lang) } catch { /* ignore */ }
}
syncDocument(i18n.language)
i18n.on('languageChanged', syncDocument)

export default i18n
