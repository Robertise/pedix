import { useTranslation } from 'react-i18next'

/**
 * A real screenshot of the app, taken in the current language and theme.
 * Files live in /public/welcome as <name>-<lang>-<theme>.webp; the theme is switched by the `dark` class, so both are rendered and one is hidden.
 */
export function WelcomeShot({ name, alt, width, height, className = '', forceTheme = null }) {
  const { i18n } = useTranslation()
  const lang = i18n.language === 'vi' ? 'vi' : 'en'
  const img = (theme, hide = '') => (
    <img
      src={`/welcome/${name}-${lang}-${theme}.webp`}
      alt={alt}
      width={width}
      height={height}
      loading="lazy"
      decoding="async"
      className={`h-auto w-full ${hide}`}
    />
  )
  return (
    <figure className={`overflow-hidden rounded-2xl border shadow-soft ${forceTheme === 'dark' ? 'border-white/15 bg-[#091830]' : 'border-outline-variant bg-surface-container-lowest'} ${className}`}>
      {forceTheme ? img(forceTheme) : (
        <>
          {img('light', 'dark:hidden')}
          {img('dark', 'hidden dark:block')}
        </>
      )}
    </figure>
  )
}
