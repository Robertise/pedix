import { useEffect, useRef, useState } from 'react'
import { motion } from 'framer-motion'
import { useTranslation } from 'react-i18next'
import MessageBubble from './MessageBubble'
import Composer from './Composer'
import ConversationStarter from './ConversationStarter'
import StatusRing from './StatusRing'
import UsageLimitNotice from './UsageLimitNotice'
import { emergencyNumbers } from './emergencyNumbers'
import StaleProfileBanner from '../Profiles/StaleProfileBanner'
import { profileApi } from '../../api/client'
import { useAuthStore } from '../../store/authStore'
import { useAppStore, GUEST_PROFILE_ID } from '../../store/appStore'
import { useChatStore } from '../../store/chatStore'

const STALE_DAYS = 30
const NEAR_BOTTOM_PX = 120

/** The selected child profile, but only when its details are 30 days old or more: { profile, days } or null. */
function useStaleProfile(profileId) {
  const { user } = useAuthStore()
  const [profile, setProfile] = useState(null)

  useEffect(() => {
    let alive = true
    async function load() {
      let found = null
      if (user && profileId) {
        try {
          found = (await profileApi.list()).data.find((p) => p.profile_id === profileId) || null
        } catch { /* the reminder is optional */ }
      }
      if (alive) setProfile(found && { ...found, checkedAt: Date.now() })
    }
    load()
    window.addEventListener('profilesUpdated', load)
    return () => { alive = false; window.removeEventListener('profilesUpdated', load) }
  }, [user, profileId])

  if (!profile?.last_updated) return null
  const days = Math.floor((profile.checkedAt - new Date(profile.last_updated)) / 86_400_000)
  return days >= STALE_DAYS ? { profile, days } : null
}

/**
 * Follows the conversation. A sent message and the running steps are followed at the bottom; when an answer arrives,
 * the view stops at its top, so a long answer is read from its first line. Someone who scrolled up is left alone.
 */
function useFollowConversation(messages) {
  const ref = useRef(null)
  const shown = useRef({ count: 0, settled: false, first: true })
  const last = messages.at(-1)
  const settled = last?.role === 'agent' && last.content?.type !== 'streaming'

  useEffect(() => {
    const box = ref.current
    if (!box || messages.length === 0) return
    const before = shown.current
    shown.current = { count: messages.length, settled, first: false }
    const isNew = before.count !== messages.length || before.settled !== settled
    if (!isNew && box.scrollHeight - box.scrollTop - box.clientHeight > NEAR_BOTTOM_PX) return
    const calm = before.first || window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
    const answer = settled && box.querySelector('[data-last="true"]')
    if (answer && !isNew) return
    box.scrollTo?.({ top: answer ? answer.offsetTop - 20 : box.scrollHeight, behavior: calm ? 'auto' : 'smooth' })
  }, [messages, settled])

  return ref
}

export default function ChatWindow({ onShowTrace }) {
  const { t, i18n } = useTranslation()
  const { user } = useAuthStore()
  const {
    selectedProfileId, setShowAuthModal, setShowProfileModal, setEditingProfile, dismissedStaleReminders, dismissStaleReminder,
  } = useAppStore()
  const {
    messages, loading, usageLimit, draft, setDraft, selectedIndex, cardDrafts, saveCard, send,
  } = useChatStore()
  // The backend gets a real profile id or null, never the "guest" marker
  const profileId = selectedProfileId === GUEST_PROFILE_ID ? null : selectedProfileId
  const stale = useStaleProfile(profileId)
  const scrollRef = useFollowConversation(messages)
  const inputRef = useRef(null)

  // displayText: what the parent's bubble shows, when it differs from what the backend gets
  // extra:       structured answers of a question card
  const submit = (text, displayText, extra) => {
    if (!text.trim() || loading) return
    if (!user) {
      setShowAuthModal(true)
      return
    }
    send(text, { displayText, extra, profileId })
  }

  const empty = messages.length === 0
  const composer = (
    <div className="flex w-full flex-col gap-2">
      {usageLimit && <UsageLimitNotice limit={usageLimit} />}
      <Composer
        value={draft}
        onChange={setDraft}
        onSend={() => submit(draft)}
        busy={loading}
        inputRef={inputRef}
        placeholder={t(empty ? 'chat.placeholder' : 'chat.placeholderNext')}
        onKeyboardOpen={() => { const box = scrollRef.current; if (box) box.scrollTop = box.scrollHeight }}
      />
    </div>
  )
  const safetyLine = (
    <p className="text-center text-label-sm font-normal leading-5 text-on-surface-variant">
      {t('chat.safetyLine')}{' '}
      {emergencyNumbers(i18n.language).map(({ number, place }, i) => (
        <span key={number}>
          {i > 0 && `${t('chat.or')} `}
          <a href={`tel:${number}`} className="rounded-sm font-semibold text-primary underline-offset-2 hover:underline">{number}</a>
          {place && ` (${place})`}{' '}
        </span>
      ))}
    </p>
  )

  return (
    <main className="relative flex min-h-0 min-w-0 flex-1 flex-col bg-background">
      {stale && !dismissedStaleReminders[selectedProfileId] && (
        <StaleProfileBanner
          profile={stale.profile}
          daysStale={stale.days}
          onUpdateWeight={() => { setEditingProfile(stale.profile); setShowProfileModal(true) }}
          onDismiss={() => dismissStaleReminder(selectedProfileId)}
        />
      )}

      {empty ? (
        <div className="flex min-h-0 flex-1 flex-col overflow-y-auto px-4 py-6 md:px-8">
          <motion.div
            initial={{ opacity: 0, y: 12 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.5, ease: [0.16, 1, 0.3, 1] }}
            className="m-auto flex w-full max-w-[42.5rem] flex-col items-center gap-4 text-center"
          >
            <StatusRing size={72} className="[--ring:var(--color-primary)]" />
            <h1 className="text-headline-lg-mobile text-on-surface sm:text-headline-lg">{t('chat.title')}</h1>
            <p className="max-w-[50ch] text-body-md text-on-surface-variant">{t('chat.emptyLead')}</p>
            <div className="mt-2 w-full">{composer}</div>
            <ConversationStarter
              onExample={(text) => { setDraft(text); inputRef.current?.focus() }}
              onSend={submit}
            />
            {safetyLine}
          </motion.div>
        </div>
      ) : (
        <>
          <div ref={scrollRef} className="scroll-thin relative min-h-0 flex-1 overflow-y-auto px-4 pb-8 pt-6 md:px-8">
            <div className="mx-auto flex w-full max-w-[47.5rem] flex-col gap-6">
              {messages.map((msg, idx) => (
                <motion.div
                  key={idx}
                  data-last={idx === messages.length - 1}
                  initial={{ opacity: 0, y: 12 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={{ duration: 0.35, ease: [0.16, 1, 0.3, 1] }}
                >
                  <MessageBubble
                    role={msg.role}
                    content={msg.content}
                    onQuickReply={submit}
                    isLastMessage={idx === messages.length - 1}
                    loading={loading}
                    isSelected={idx === selectedIndex}
                    onSelectTrace={() => onShowTrace(idx)}
                    savedCard={cardDrafts[idx]}
                    onSaveCard={(card) => saveCard(idx, card)}
                  />
                </motion.div>
              ))}
            </div>
          </div>

          <div className="shrink-0 px-3 pb-2.5 md:px-8">
            <div className="mx-auto flex w-full max-w-[47.5rem] flex-col gap-2">
              {composer}
              {safetyLine}
            </div>
          </div>
        </>
      )}
    </main>
  )
}
