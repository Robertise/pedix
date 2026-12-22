import { useState, useRef, useEffect } from 'react'
import { motion } from 'framer-motion'
import { useTranslation } from 'react-i18next'
import MessageBubble from './MessageBubble'
import ConversationStarter from './ConversationStarter'
import UsageLimitNotice from './UsageLimitNotice'
import StaleProfileBanner from '../Profiles/StaleProfileBanner'
import { chatApi, profileApi } from '../../api/client'
import { useAuthStore } from '../../store/authStore'
import { useAppStore, GUEST_PROFILE_ID } from '../../store/appStore'
import { applyStage, endLive, startLive } from './liveTrace'
import { usageLimitOf } from './usageLimit'

export default function ChatWindow({ messages, setMessages, selectedMessageIndex, onSelectMessage }) {
  const { t } = useTranslation()
  const { user } = useAuthStore()
  const {
    selectedProfileId,
    setIsChatActive,
    setShowProfileModal,
    setEditingProfile,
    dismissedStaleReminders,
    dismissStaleReminder,
  } = useAppStore()
  // Map sentinel "guest" → null so the backend receives a real profile_id or null
  const apiProfileId = (!selectedProfileId || selectedProfileId === GUEST_PROFILE_ID)
    ? null
    : selectedProfileId
  const [input, setInput] = useState('')
  const [loading, setLoading] = useState(false)
  const [usageLimit, setUsageLimit] = useState(null)   // the limit that refused the last message, if any
  const [sessionId, setSessionId] = useState(null)
  const [activeProfile, setActiveProfile] = useState(null)
  const messagesEndRef = useRef(null)
  const messagesContainerRef = useRef(null)
  const textareaRef = useRef(null)
  const activeSourceRef = useRef(null)

  useEffect(() => {
    async function checkProfileStaleness() {
      if (!user || !selectedProfileId || selectedProfileId === GUEST_PROFILE_ID) {
        setActiveProfile(null)
        return
      }
      try {
        const res = await profileApi.list()
        const found = res.data.find(p => p.profile_id === selectedProfileId)
        setActiveProfile(found || null)
      } catch {
        setActiveProfile(null)
      }
    }
    checkProfileStaleness()
    window.addEventListener('profilesUpdated', checkProfileStaleness)
    return () => window.removeEventListener('profilesUpdated', checkProfileStaleness)
  }, [user, selectedProfileId])

  let daysStale = 0
  let isStale = false
  if (activeProfile && activeProfile.last_updated) {
    const lastUpdatedDate = new Date(activeProfile.last_updated)
    const now = new Date()
    daysStale = Math.floor((now - lastUpdatedDate) / (1000 * 60 * 60 * 24))
    isStale = daysStale >= 30
  }

  const showStaleBanner = isStale && !dismissedStaleReminders[selectedProfileId]

  const handleUpdateWeightNow = () => {
    if (activeProfile) {
      setEditingProfile(activeProfile)
      setShowProfileModal(true)
    }
  }

  const handleDismissStaleBanner = () => {
    if (selectedProfileId) {
      dismissStaleReminder(selectedProfileId)
    }
  }

  useEffect(() => {
    return () => {
      if (activeSourceRef.current) {
        activeSourceRef.current.close()
      }
    }
  }, [])

  useEffect(() => {
    if (textareaRef.current && input === '') {
      textareaRef.current.style.height = ''
    }
  }, [input])

  const scrollToBottom = () => {
    if (messagesContainerRef.current) {
      messagesContainerRef.current.scrollTop = messagesContainerRef.current.scrollHeight
    }
  }

  useEffect(() => {
    scrollToBottom()
  }, [messages])

  useEffect(() => {
    setIsChatActive(messages.length > 0)
  }, [messages.length, setIsChatActive])

  const startSession = async () => {
    try {
      const res = await chatApi.createSession(apiProfileId)
      setSessionId(res.data.session_id)
      return res.data.session_id
    } catch (err) {
      console.error('Failed to create session', err)
      return null
    }
  }

  const { setShowAuthModal } = useAppStore()

  // textToSend  — what gets sent to the backend (may contain a token prefix)
  // displayText — what is shown in the user bubble (defaults to textToSend)
  // extra       — structured answers of a question card: { answers, note } (optional)
  const handleSendWithText = async (textToSend, displayText, extra) => {
    if (!textToSend.trim() || loading) return

    // Block unauthenticated users — open login modal instead
    if (!user) {
      setShowAuthModal(true)
      return
    }

    const bubbleText = (displayText || textToSend).trim()
    const payloadText = textToSend.trim()
    const userMessage = { role: 'user', content: bubbleText }
    setInput('')
    setUsageLimit(null)
    setMessages(prev => [...prev, userMessage])
    setLoading(true)

    let currentSessionId = sessionId
    if (!currentSessionId) {
      currentSessionId = await startSession()
      if (!currentSessionId) {
        setMessages(prev => [...prev, { role: 'agent', content: { type: 'error', reason: t('chat.errConnect') } }])
        setLoading(false)
        return
      }
    }

    // Step 1: Register message to get request_id
    let requestId
    try {
      const res = await chatApi.registerMessage(currentSessionId, payloadText, apiProfileId, extra)
      requestId = res.data.request_id
    } catch (err) {
      const limit = usageLimitOf(err)
      if (limit) {
        // Nothing was sent, so take the bubble back: typed text returns to the box, and a question card stays open
        // with its answers.
        setMessages(prev => prev.filter(m => m !== userMessage))
        if (!displayText) setInput(payloadText)
        setUsageLimit(limit)
        setLoading(false)
        return
      }
      console.error('Failed to register message:', err)
      setMessages(prev => [...prev, {
        role: 'agent',
        content: { type: 'error', reason: t('chat.errSend') }
      }])
      setLoading(false)
      return
    }

    // Add streaming placeholder with a stable id. Its `trace` is what the reasoning panel draws while the agents run
    // (ChatPage reads it); it becomes `reasoning_trace` when the answer replaces the placeholder.
    let trace = { live: startLive(Date.now()), latencies: {} }
    const streamingMsgId = `streaming_${Date.now()}`
    setMessages(prev => [...prev, {
      role: 'agent',
      id: streamingMsgId,
      content: { type: 'streaming', trace },
    }])

    // Step 2: Open SSE stream
    const { token } = useAuthStore.getState()
    const source = chatApi.openStream(requestId, token)
    activeSourceRef.current = source

    // An error keeps the steps that did finish, so the panel shows how far the run got
    const failed = (reason) => ({
      type: 'error', reason,
      ...(trace.live.rows.length > 0 && { reasoning_trace: { ...trace, live: endLive(trace.live, Date.now()) } }),
    })

    source.onmessage = (event) => {
      const sseEvent = JSON.parse(event.data)

      if (sseEvent.event === 'heartbeat') return  // No-op — just keeps ALB alive

      if (sseEvent.event === 'stage_update') {
        trace = { ...trace, live: applyStage(trace.live, sseEvent, Date.now()) }
        if (sseEvent.stage && sseEvent.status === 'done') {
          // The legacy pipeline's panel reads one key per stage
          if (sseEvent.data) trace = { ...trace, [sseEvent.stage]: sseEvent.data }
          if (sseEvent.latency_ms != null) {
            trace = { ...trace, latencies: { ...trace.latencies, [sseEvent.stage]: sseEvent.latency_ms } }
          }
        }
        const next = { type: 'streaming', trace }
        setMessages(prev => prev.map(m => (m.id === streamingMsgId ? { ...m, content: next } : m)))
      }

      if (sseEvent.event === 'final_response') {
        // Replace streaming placeholder with real response.
        // The live rows stay attached, so the panel keeps them and only adds the conclusion.
        const finalContent = {
          ...sseEvent.data,
          reasoning_trace: {
            ...(sseEvent.data.reasoning_trace || {}),
            latencies: trace.latencies,
            live: endLive(trace.live, Date.now()),
          },
        }
        setMessages(prev => prev.map(m =>
          m.id === streamingMsgId
            ? { ...m, id: undefined, content: finalContent }
            : m
        ))
      }

      if (sseEvent.event === 'error') {
        setMessages(prev => prev.map(m =>
          m.id === streamingMsgId
            ? { ...m, id: undefined, content: failed(sseEvent.message) }
            : m
        ))
        source.close()
        activeSourceRef.current = null
        setLoading(false)
      }

      if (sseEvent.event === 'done') {
        source.close()
        activeSourceRef.current = null
        setLoading(false)
      }
    }

    source.onerror = () => {
      setMessages(prev => prev.map(m =>
        m.id === streamingMsgId
          ? { ...m, id: undefined, content: failed(t('chat.errLost')) }
          : m
      ))
      source.close()
      activeSourceRef.current = null
      setLoading(false)
    }
  }

  const handleSend = () => handleSendWithText(input)

  // Called when user clicks a confirmation button (e.g. "I'm asking to learn in general").
  // Sends the prefixed token to backend but shows the clean option text in the user bubble.
  const handleConfirmReply = async (option, tokenPrefix) => {
    if (loading) return  // guard against double-click before re-render
    const prefixedMessage = `${tokenPrefix} ${option}`
    await handleSendWithText(prefixedMessage, option)
  }

  // payload     — what gets sent to backend (may contain token prefix from ConversationStarter)
  // displayText — clean label shown in user bubble (optional, defaults to payload)
  // extra       — structured answers when the reply comes from a question card (optional)
  const handleQuickReply = async (payload, displayText, extra) => {
    if (!displayText) setInput(payload)
    await handleSendWithText(payload, displayText, extra)
  }

  const handleKeyDown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      handleSend()
    }
  }

  const empty = messages.length === 0
  const placeholder = window.innerWidth < 640
    ? (selectedProfileId ? t('chat.placeholderShort') : t('chat.placeholderShortNoProfile'))
    : (selectedProfileId ? t('chat.placeholderLong') : t('chat.placeholderLongNoProfile'))

  const composer = (
    <div className="flex w-full flex-col gap-2">
      {usageLimit && <UsageLimitNotice limit={usageLimit} />}
      <div className="relative w-full">
        <textarea
          ref={textareaRef}
          aria-label={placeholder}
          className="block max-h-[150px] min-h-[52px] w-full resize-none rounded-2xl border border-outline bg-surface-container-lowest py-3.5 pl-4 pr-14 text-body-sm text-on-surface shadow-soft placeholder:text-on-surface-variant/70 focus:border-primary focus:outline-none focus:ring-1 focus:ring-primary disabled:opacity-60 sm:text-body-md"
          placeholder={placeholder}
          rows={1}
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onFocus={() => {
            // Aggressively prevent native scroll-into-view on mobile keyboards.
            // Browsers apply this across multiple animation frames, so we must
            // fight back across multiple frames too.
            window.scrollTo(0, 0)
            document.documentElement.scrollTop = 0
            document.body.scrollTop = 0

            let frameCount = 0
            const lockScroll = () => {
              window.scrollTo(0, 0)
              document.documentElement.scrollTop = 0
              document.body.scrollTop = 0
              frameCount++
              if (frameCount < 10) {
                requestAnimationFrame(lockScroll)
              } else {
                scrollToBottom()
              }
            }
            requestAnimationFrame(lockScroll)
          }}
          onKeyDown={handleKeyDown}
          disabled={loading}
          onInput={(e) => { e.target.style.height = ''; e.target.style.height = Math.min(e.target.scrollHeight, 150) + 'px'; }}
        />
        <button
          type="button"
          aria-label={t('chat.send')}
          className="absolute bottom-2 right-2 flex size-9 items-center justify-center rounded-full bg-primary text-on-primary transition-colors hover:bg-surface-tint focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary disabled:cursor-not-allowed disabled:bg-surface-container-high disabled:text-on-surface-variant"
          onClick={handleSend}
          disabled={!input.trim() || loading}
        >
          <span className="material-symbols-outlined text-[20px]" aria-hidden="true">arrow_upward</span>
        </button>
      </div>
    </div>
  )

  return (
    <main className="relative flex min-h-0 min-w-0 flex-1 flex-col bg-background">
      {showStaleBanner && (
        <div className="shrink-0 px-4 pt-3 md:px-8">
          <div className="mx-auto w-full max-w-[48rem]">
            <StaleProfileBanner
              profile={activeProfile}
              daysStale={daysStale}
              onUpdateWeight={handleUpdateWeightNow}
              onDismiss={handleDismissStaleBanner}
            />
          </div>
        </div>
      )}

      {empty ? (
        <div className="flex min-h-0 flex-1 flex-col items-center justify-center overflow-y-auto px-4 py-8 md:px-8">
          <motion.div
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.25 }}
            className="flex w-full max-w-[40rem] flex-col items-center gap-6"
          >
            <div className="flex flex-col items-center gap-3 text-center">
              <img src="/logo_light.png" alt="Pedix" width="48" height="48" className="size-12 object-contain dark:hidden" />
              <img src="/logo_dark.png" alt="Pedix" width="48" height="48" className="hidden size-12 object-contain dark:block" />
              <h1 className="text-headline-md text-on-surface">{t('chat.title')}</h1>
              <p className="max-w-[30rem] text-body-sm text-on-surface-variant">{t('chat.emptyLead')}</p>
            </div>
            {composer}
            <ConversationStarter onSelect={handleQuickReply} />
          </motion.div>
        </div>
      ) : (
        <>
          <div ref={messagesContainerRef} className="min-h-0 flex-1 overflow-y-auto px-4 py-6 md:px-8">
            <div className="mx-auto flex w-full max-w-[48rem] flex-col gap-6">
              {messages.map((msg, idx) => (
                <motion.div
                  key={idx}
                  initial={{ opacity: 0, y: 8 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={{ duration: 0.2 }}
                  className="w-full"
                >
                  <MessageBubble
                    role={msg.role}
                    content={msg.content}
                    onQuickReply={handleQuickReply}
                    onConfirmReply={handleConfirmReply}
                    isLastMessage={idx === messages.length - 1}
                    loading={loading}
                    isSelected={idx === selectedMessageIndex}
                    onSelectTrace={() => onSelectMessage(idx)}
                  />
                </motion.div>
              ))}
              <div ref={messagesEndRef} className="h-4" />
            </div>
          </div>

          <div className="shrink-0 px-4 pb-3 pt-2 md:px-8">
            <div className="mx-auto flex w-full max-w-[48rem] flex-col gap-2">
              {composer}
              <p className="flex items-center justify-center gap-1.5 text-center text-label-sm font-normal text-on-surface-variant">
                <span className="material-symbols-outlined text-[14px]" aria-hidden="true">lock</span>
                {t('chat.privacy')}
              </p>
            </div>
          </div>
        </>
      )}
    </main>
  )
}
