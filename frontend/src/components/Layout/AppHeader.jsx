import { Link } from 'react-router-dom'

const FOCUS = 'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary'

/** Text link inside the bar. It is a pill so its hover shape matches the buttons beside it. */
export const HEADER_LINK = `inline-flex h-9 items-center whitespace-nowrap rounded-full px-3.5 text-label-md text-on-surface-variant transition-colors hover:bg-surface-container hover:text-on-surface ${FOCUS}`
/** Round 38px button: language, theme, menu. */
export const HEADER_ROUND = `inline-flex size-[38px] shrink-0 items-center justify-center rounded-full border border-outline-variant bg-surface text-on-surface transition-[background-color,border-color,transform] hover:border-outline hover:bg-surface-container active:scale-95 ${FOCUS}`
/** The one main action of the bar. */
export const HEADER_CTA = `inline-flex h-10 shrink-0 items-center justify-center gap-2 whitespace-nowrap rounded-full bg-primary px-5 text-label-md text-on-primary transition-colors hover:bg-surface-tint ${FOCUS}`

/** Logo and wordmark. The image follows the theme through CSS, so there is no flash when the theme changes. */
export function Brand({ to = '/', onClick, note, className = '' }) {
  return (
    <Link to={to} onClick={onClick} aria-label="Pedix" className={`flex min-w-0 items-center gap-2.5 rounded-full pr-2 ${FOCUS} ${className}`}>
      <img src="/logo_light.png" alt="" width="34" height="34" className="block size-[34px] shrink-0 object-contain dark:hidden" />
      <img src="/logo_dark.png" alt="" width="34" height="34" className="hidden size-[34px] shrink-0 object-contain dark:block" />
      <span className="font-headline-sm text-headline-sm leading-none text-on-surface">Pedix</span>
      {note}
    </Link>
  )
}

/**
 * The one top bar of the app: brand on the left, an optional centre, actions on the right.
 * Every page uses it, so the bar keeps the same height, surface and spacing everywhere.
 * `contained` lines the content up with the reading width of the landing page.
 */
export default function AppHeader({ left, center, children, contained = false, after = null }) {
  return (
    <header className="sticky top-0 z-40 w-full shrink-0 border-b border-outline-variant bg-surface">
      <div className={`flex h-16 w-full items-center gap-2 sm:gap-4 ${contained ? 'mx-auto max-w-6xl px-4 md:px-6' : 'px-3 md:px-5'}`}>
        <div className="flex min-w-0 items-center gap-1.5 md:flex-1">{left}</div>
        {center && <div className="flex min-w-0 flex-1 items-center justify-center md:flex-none">{center}</div>}
        <div className="ml-auto flex shrink-0 items-center justify-end gap-1.5 md:flex-1 sm:gap-2">{children}</div>
      </div>
      {after}
    </header>
  )
}
