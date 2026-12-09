import { useTranslation } from 'react-i18next'
import { useThemeStore } from '../../store/themeStore'

export default function ThemeToggle() {
  const { t } = useTranslation()
  const { theme, setTheme } = useThemeStore()

  const toggleTheme = () => {
    setTheme(theme === 'light' ? 'dark' : 'light')
  }

  const getIcon = () => {
    return theme === 'light' ? 'light_mode' : 'dark_mode'
  }

  const getTooltip = () => {
    return theme === 'light' ? t('nav.lightMode') : t('nav.darkMode')
  }

  return (
    <button
      onClick={toggleTheme}
      title={getTooltip()}
      className="w-10 h-10 rounded-full flex items-center justify-center text-on-surface-variant hover:bg-surface-variant/50 transition-colors"
    >
      <span className="material-symbols-outlined text-[20px]">{getIcon()}</span>
    </button>
  )
}
