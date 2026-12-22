import { useEffect, useRef } from 'react'
import { AnimatePresence, motion } from 'framer-motion'
import { useTranslation } from 'react-i18next'
import ReasoningTrace from './ReasoningTrace'
import { SMOOTH_EASE } from '../Welcome/motionTokens'

/** The reasoning panel for phones, tablets and small laptops: it slides over the chat from the right. */
export default function TraceSheet({ open, onClose, trace, isStreaming }) {
  const { t } = useTranslation()
  const ref = useRef(null)

  useEffect(() => {
    if (!open) return undefined
    const opener = document.activeElement
    ref.current?.focus()
    const onKey = (e) => { if (e.key === 'Escape') onClose() }
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('keydown', onKey)
      opener?.focus?.()
    }
    // onClose is a new function on every render; the sheet only needs the one from when it opened
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open])

  return (
    <AnimatePresence>
      {open && (
        <div className="fixed inset-0 z-50 xl:hidden">
          <motion.div
            className="scrim absolute inset-0"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={onClose}
          />
          <motion.div
            ref={ref}
            role="dialog"
            aria-modal="true"
            aria-label={t('trace.title')}
            tabIndex={-1}
            initial={{ x: '100%' }}
            animate={{ x: 0 }}
            exit={{ x: '100%' }}
            transition={{ duration: 0.32, ease: SMOOTH_EASE }}
            className="absolute inset-y-0 right-0 w-full max-w-[420px] overflow-hidden bg-surface shadow-soft-lg outline-none sm:rounded-l-3xl"
          >
            <ReasoningTrace trace={trace} isStreaming={isStreaming} isOpen isSheet onToggle={onClose} />
          </motion.div>
        </div>
      )}
    </AnimatePresence>
  )
}
