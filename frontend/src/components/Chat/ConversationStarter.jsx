import { useTranslation } from 'react-i18next'

// Token prefix used by backend to identify this as the 'Learn' starter button.
// The clean display message is what the user sees in their bubble.
const GENERAL_INTRO_TOKEN = '__GENERAL_INTRO__'

// Keys into the i18n catalog (chat.starter<Name>Label / Message / Desc).
const STARTERS = [
  { key: 'starterSymptoms', token: null },                   // goes through normal flow
  { key: 'starterGeneral', token: GENERAL_INTRO_TOKEN },     // bypasses RAG, returns predefined rich intro
]

// onSelect(payload, displayLabel)
//   payload      — what gets sent to backend (may contain token prefix)
//   displayLabel — what gets shown in user bubble (always clean, no token)
export default function ConversationStarter({ onSelect }) {
  const { t } = useTranslation()
  return (
    <div className="flex flex-col sm:flex-row gap-sm sm:gap-md w-full mt-xs px-2 sm:px-0">
      {STARTERS.map((starter, i) => (
        <button
          key={i}
          onClick={() => {
            const message = t(`chat.${starter.key}Message`)
            const payload = starter.token
              ? `${starter.token} ${message}`
              : message
            // Pass both payload (to send) and clean message (to display)
            onSelect(payload, message)
          }}
          className="flex-1 flex flex-col items-start gap-xs bg-surface-container dark:bg-surface-container-high hover:bg-surface-container-high rounded-xl sm:rounded-2xl p-3 sm:px-md sm:py-sm text-left transition-all hover:shadow-sm active:scale-[0.99]"
        >
          <div className="flex items-center gap-xs">
            <span className="text-label-sm sm:text-label-md font-label-md text-on-surface font-bold">
              {t(`chat.${starter.key}Label`)}
            </span>
          </div>
          <span className="text-body-xs sm:text-body-sm text-on-surface-variant text-xs sm:text-sm">
            {t(`chat.${starter.key}Desc`)}
          </span>
        </button>
      ))}
    </div>
  )
}
