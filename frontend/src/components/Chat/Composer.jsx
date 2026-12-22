import { useEffect, useRef } from 'react'
import { useTranslation } from 'react-i18next'

const MAX_HEIGHT = 160

/**
 * The message box: one pill with a round send button. Enter sends, Shift+Enter starts a new line. It stays editable
 * while an answer is being written, so the next message can be prepared; only sending waits.
 */
export default function Composer({ value, onChange, onSend, busy, placeholder, inputRef, onKeyboardOpen }) {
  const { t } = useTranslation()
  const ownRef = useRef(null)
  const ref = inputRef || ownRef

  // Grow with the text, also when the text is set from outside (an example, or a message that was refused)
  useEffect(() => {
    const el = ref.current
    if (!el) return
    el.style.height = ''
    if (value) el.style.height = `${Math.min(el.scrollHeight, MAX_HEIGHT)}px`
  }, [value, ref])

  // Mobile browsers scroll the page to a focused field, across several frames, which would push the fixed layout away.
  // Hold the page at the top for those frames.
  const onFocus = () => {
    if (!window.matchMedia?.('(pointer: coarse)').matches) return
    let frame = 0
    const hold = () => {
      window.scrollTo(0, 0)
      document.documentElement.scrollTop = 0
      document.body.scrollTop = 0
      frame += 1
      if (frame < 10) requestAnimationFrame(hold)
      else onKeyboardOpen?.()
    }
    hold()
  }

  return (
    <div className="flex w-full items-end gap-2 rounded-[30px] border border-outline-soft bg-surface py-[7px] pl-5 pr-[7px] text-left shadow-soft-lg transition-[border-color,box-shadow] focus-within:border-primary focus-within:shadow-ring">
      <textarea
        ref={ref}
        rows={1}
        aria-label={placeholder}
        placeholder={placeholder}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        onFocus={onFocus}
        onKeyDown={(e) => {
          // isComposing: Enter also confirms a word in Vietnamese and other input methods, and must not send then
          if (e.key !== 'Enter' || e.shiftKey || e.nativeEvent.isComposing) return
          e.preventDefault()
          onSend()
        }}
        className="scroll-thin block max-h-40 min-h-[42px] min-w-0 flex-1 resize-none border-0 bg-transparent px-0 py-[8.5px] text-body-md text-on-surface placeholder:text-on-surface-variant focus:ring-0 focus-visible:shadow-none"
      />
      <button
        type="button"
        aria-label={t('chat.send')}
        onClick={onSend}
        disabled={!value.trim() || busy}
        className="flex size-[42px] shrink-0 items-center justify-center rounded-full bg-primary text-on-primary transition-[background-color,transform] hover:bg-surface-tint active:scale-95 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary disabled:cursor-not-allowed disabled:bg-surface-container-high disabled:text-on-surface-variant"
      >
        <span className="material-symbols-outlined text-[20px]" aria-hidden="true">arrow_upward</span>
      </button>
    </div>
  )
}
