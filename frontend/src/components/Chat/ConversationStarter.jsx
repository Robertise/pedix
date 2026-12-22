import { useTranslation } from 'react-i18next'

// Token prefix the backend reads as "show the general introduction": it skips retrieval and returns a fixed answer.
const GENERAL_INTRO_TOKEN = '__GENERAL_INTRO__'
const CHIP = 'inline-flex min-h-10 items-center gap-2 rounded-full border border-outline-variant bg-surface px-4 py-2 text-left text-body-sm text-on-surface transition-colors hover:border-primary hover:bg-accent-wash focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary'

/**
 * Ways to begin. An example only fills the message box, because the parent has to make it true for their own child
 * before it is sent; the general topic is sent at once.
 */
export default function ConversationStarter({ onExample, onSend }) {
  const { t } = useTranslation()
  return (
    <div className="flex w-full flex-wrap justify-center gap-2">
      {[t('chat.example1'), t('chat.example2'), t('chat.example3')].map((example) => (
        <button key={example} type="button" onClick={() => onExample(example)} className={CHIP}>{example}</button>
      ))}
      <button
        type="button"
        onClick={() => onSend(`${GENERAL_INTRO_TOKEN} ${t('chat.starterGeneralMessage')}`, t('chat.starterGeneralMessage'))}
        className={CHIP}
      >
        <span className="material-symbols-outlined text-[18px] text-primary" aria-hidden="true">menu_book</span>
        {t('chat.starterGeneralLabel')}
      </button>
    </div>
  )
}
