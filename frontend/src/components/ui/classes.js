// Shared class strings for the plain controls used by forms, dialogs and the admin pages.
// Keeping them in one place is what makes every button and field in the app look like one family.
// Shape rule: things you press are fully round, things that hold content have soft corners (16 to 26px).
const FOCUS = 'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary'

export const BTN_PRIMARY = `inline-flex items-center justify-center gap-1.5 rounded-full bg-primary px-5 py-2.5 text-label-md text-on-primary transition-colors hover:bg-surface-tint disabled:cursor-not-allowed disabled:opacity-50 ${FOCUS}`
export const BTN_SECONDARY = `inline-flex items-center justify-center gap-1.5 rounded-full border border-outline-variant bg-surface-container-lowest px-5 py-2.5 text-label-md text-on-surface transition-colors hover:bg-surface-container-low disabled:opacity-50 ${FOCUS}`
export const BTN_DANGER = `inline-flex items-center justify-center gap-1.5 rounded-full border border-outline-variant bg-surface-container-lowest px-5 py-2.5 text-label-md text-error transition-colors hover:bg-error-container disabled:opacity-50 ${FOCUS}`
export const BTN_DANGER_SOLID = `inline-flex items-center justify-center gap-1.5 rounded-full bg-emergency px-5 py-2.5 text-label-md text-on-error transition-[filter] hover:brightness-110 disabled:opacity-50 ${FOCUS}`
export const BTN_GHOST = `inline-flex items-center justify-center gap-1.5 rounded-full px-4 py-2.5 text-label-md text-on-surface-variant transition-colors hover:bg-surface-container hover:text-on-surface disabled:opacity-50 ${FOCUS}`
export const BTN_ICON = `inline-flex size-9 items-center justify-center rounded-full text-on-surface-variant transition-colors hover:bg-surface-container hover:text-on-surface ${FOCUS}`
export const LINK_BTN = `rounded text-label-md text-primary underline-offset-4 hover:underline disabled:text-on-surface-variant disabled:no-underline ${FOCUS}`

export const FIELD = 'flex flex-col rounded-2xl border border-outline bg-surface-container-lowest px-4 py-2 transition-colors focus-within:border-primary focus-within:ring-1 focus-within:ring-primary'
export const FIELD_LABEL = 'mb-0.5 text-label-sm text-on-surface-variant'
export const FIELD_INPUT = 'w-full border-0 bg-transparent p-0 text-body-md text-on-surface placeholder:text-on-surface-variant focus:outline-none focus:ring-0'

export const ALERT = 'rounded-2xl bg-error-container p-3 text-center text-body-sm text-on-error-container'
export const CARD = 'rounded-3xl border border-outline-variant bg-surface p-5 sm:p-6'
