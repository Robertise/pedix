import { useTranslation } from 'react-i18next'
import { useThemeStore } from '../../store/themeStore'

export default function ThemeToggle() {
  const { t } = useTranslation()
  const { theme, setTheme } = useThemeStore()
  const dark = theme === 'dark'

  return (
    <button
      type="button"
      onClick={() => setTheme(dark ? 'light' : 'dark')}
      title={dark ? t('nav.lightMode') : t('nav.darkMode')}
      aria-label={dark ? t('nav.lightMode') : t('nav.darkMode')}
      className="w-9 h-9 rounded-lg flex items-center justify-center text-on-surface-variant hover:bg-surface-container hover:text-on-surface transition-colors"
    >
      <span className="material-symbols-outlined text-[20px]" aria-hidden="true">{dark ? 'light_mode' : 'dark_mode'}</span>
    </button>
  )
}
