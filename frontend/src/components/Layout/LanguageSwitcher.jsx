import { useTranslation } from 'react-i18next'
import { SUPPORTED_LANGS, setLang } from '../../i18n'

/**
 * Two-option language toggle (EN | VI). The choice is saved in localStorage
 * and sent to the backend as `lang` with every chat message, so the reply
 * language follows the UI language.
 */
export default function LanguageSwitcher({ className = '' }) {
  const { t, i18n } = useTranslation()

  return (
    <div
      role="group"
      aria-label={t('lang.label')}
      className={`flex items-center rounded-full bg-surface-container dark:bg-surface-container-high p-0.5 ${className}`}
    >
      {SUPPORTED_LANGS.map((code) => {
        const active = i18n.language === code
        return (
          <button
            key={code}
            type="button"
            onClick={() => setLang(code)}
            title={t(`lang.${code}`)}
            aria-pressed={active}
            className={`px-2.5 py-1 rounded-full text-[11px] sm:text-xs font-bold uppercase tracking-wide transition-colors ${
              active ? 'bg-primary text-on-primary shadow-sm' : 'text-on-surface-variant hover:text-on-surface'
            }`}
          >
            {code}
          </button>
        )
      })}
    </div>
  )
}
