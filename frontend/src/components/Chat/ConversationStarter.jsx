import { useTranslation } from 'react-i18next'

// Token prefix used by backend to identify this as the 'Learn' starter button.
// The clean display message is what the user sees in their bubble.
const GENERAL_INTRO_TOKEN = '__GENERAL_INTRO__'

// Keys into the i18n catalog (chat.starter<Name>Label / Message / Desc).
const STARTERS = [
  { key: 'starterSymptoms', token: null, icon: 'stethoscope' },                   // goes through normal flow
  { key: 'starterGeneral', token: GENERAL_INTRO_TOKEN, icon: 'menu_book' },       // bypasses RAG, returns predefined rich intro
]

// onSelect(payload, displayLabel)
//   payload      — what gets sent to backend (may contain token prefix)
//   displayLabel — what gets shown in user bubble (always clean, no token)
export default function ConversationStarter({ onSelect }) {
  const { t } = useTranslation()
  return (
    <div className="grid w-full grid-cols-1 gap-3 sm:grid-cols-2">
      {STARTERS.map((starter) => (
        <button
          key={starter.key}
          type="button"
          onClick={() => {
            const message = t(`chat.${starter.key}Message`)
            const payload = starter.token ? `${starter.token} ${message}` : message
            // Pass both payload (to send) and clean message (to display)
            onSelect(payload, message)
          }}
          className="flex items-start gap-3 rounded-xl border border-outline-variant bg-surface-container-lowest p-3.5 text-left transition-colors hover:border-primary hover:bg-accent-wash focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
        >
          <span className="material-symbols-outlined mt-0.5 text-[22px] text-primary" aria-hidden="true">{starter.icon}</span>
          <span className="flex min-w-0 flex-col gap-0.5">
            <span className="text-label-md text-on-surface">{t(`chat.${starter.key}Label`)}</span>
            <span className="text-label-sm font-normal text-on-surface-variant">{t(`chat.${starter.key}Desc`)}</span>
          </span>
        </button>
      ))}
    </div>
  )
}
