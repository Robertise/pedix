import { useTranslation } from 'react-i18next'
import { SUPPORTED_LANGS, setLang } from '../../i18n'

/**
 * Two-option language switch (EN | VI). The choice is saved in localStorage
 * and sent to the backend as `lang` with every chat message, so the reply
 * language follows the UI language.
 */
export default function LanguageSwitcher({ className = '' }) {
  const { t, i18n } = useTranslation()

  return (
    <div
      role="group"
      aria-label={t('lang.label')}
      className={`flex items-center rounded-lg bg-surface-container p-0.5 ${className}`}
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
            className={`h-8 px-3 rounded-md text-label-sm font-medium focus-visible:outline-2 focus-visible:outline-primary transition-colors ${
              active ? 'bg-surface text-on-surface shadow-soft' : 'text-on-surface-variant hover:text-on-surface'
            }`}
          >
            {code.toUpperCase()}
          </button>
        )
      })}
    </div>
  )
}
