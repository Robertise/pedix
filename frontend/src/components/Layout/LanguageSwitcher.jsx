import { useTranslation } from 'react-i18next'
import { SUPPORTED_LANGS, setLang } from '../../i18n'
import { HEADER_ROUND } from './AppHeader'

/**
 * One round button that shows the language in use and switches to the next one.
 * The choice is saved in localStorage and sent to the backend as `lang` with every
 * chat message, so the reply language follows the UI language.
 */
export default function LanguageSwitcher({ className = '' }) {
  const { t, i18n } = useTranslation()
  const current = SUPPORTED_LANGS.includes(i18n.language) ? i18n.language : SUPPORTED_LANGS[0]
  const next = SUPPORTED_LANGS[(SUPPORTED_LANGS.indexOf(current) + 1) % SUPPORTED_LANGS.length]
  const label = t('lang.switchTo', { language: t(`lang.${next}`) })

  return (
    <button type="button" onClick={() => setLang(next)} title={label} aria-label={label} className={`${HEADER_ROUND} text-label-sm font-semibold ${className}`}>
      {current.toUpperCase()}
    </button>
  )
}
