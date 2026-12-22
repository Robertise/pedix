import { useLayoutEffect, useRef } from 'react'
import { useTranslation } from 'react-i18next'
import { BTN_DANGER_SOLID, BTN_GHOST, BTN_ICON, BTN_PRIMARY } from './classes'

/**
 * A dialog in the middle of the screen, on top of everything. It is the browser's own <dialog>, so focus stays inside,
 * Escape closes it and focus returns to the control that opened it. Clicking beside it does nothing: a form would lose
 * what was typed. Mount it to open it, unmount it to close it.
 */
export default function Dialog({ titleId, onClose, className = 'max-w-md', role, children }) {
  const { t } = useTranslation()
  const ref = useRef(null)
  useLayoutEffect(() => {
    const dialog = ref.current
    dialog.showModal?.()
    return () => dialog.close?.()
  }, [])
  return (
    <dialog
      ref={ref}
      role={role}
      aria-labelledby={titleId}
      onCancel={(e) => { e.preventDefault(); onClose() }}
      className={`pedix-dialog m-auto max-h-[90dvh] w-[calc(100vw-24px)] flex-col overflow-hidden rounded-3xl border border-outline-variant bg-surface text-on-surface shadow-soft-lg open:flex ${className}`}
    >
      <button type="button" onClick={onClose} aria-label={t('dialog.close')} className={`${BTN_ICON} absolute right-3.5 top-3.5 z-10`}>
        <span className="material-symbols-outlined text-[20px]" aria-hidden="true">close</span>
      </button>
      <div className="scroll-thin min-h-0 overflow-y-auto p-6 sm:p-8">{children}</div>
    </dialog>
  )
}

/** A yes / no question before something that cannot be undone. The safe choice has the focus. */
export function ConfirmDialog({ title, body, confirmLabel, danger = false, busy = false, error = null, onConfirm, onCancel }) {
  const { t } = useTranslation()
  return (
    <Dialog titleId="confirm-title" role="alertdialog" onClose={onCancel}>
      <h2 id="confirm-title" className="pr-8 text-headline-sm text-on-surface">{title}</h2>
      <p className="mt-2 text-body-md text-on-surface-variant">{body}</p>
      {error && <p role="alert" className="mt-3 text-body-sm text-error">{error}</p>}
      <div className="mt-6 flex flex-wrap justify-end gap-2">
        <button type="button" autoFocus onClick={onCancel} className={BTN_GHOST}>{t('dialog.cancel')}</button>
        <button type="button" disabled={busy} onClick={onConfirm} className={danger ? BTN_DANGER_SOLID : BTN_PRIMARY}>{confirmLabel}</button>
      </div>
    </Dialog>
  )
}
