import { create } from 'zustand'
import i18n from '../i18n'
import { chatApi } from '../api/client'
import { applyStage, endLive, startLive } from '../components/Chat/liveTrace'
import { usageLimitOf } from '../components/Chat/usageLimit'
import { useAuthStore } from './authStore'

const EMPTY = {
  messages: [],          // { role: 'user' | 'agent', content, id? }
  sessionId: null,
  loading: false,
  usageLimit: null,      // the limit that refused the last message, if any
  draft: '',             // text in the message box
  cardDrafts: {},        // answers ticked on a question card, by message index
  selectedIndex: null,   // the answer whose steps the reasoning panel shows
}

// The open event stream, and a counter that makes a cleared conversation ignore whatever still arrives for it.
let source = null
let run = 0

const closeSource = () => {
  source?.close()
  source = null
}

/**
 * The current conversation. It lives in memory only (never in localStorage, because it is about a child's health) and
 * outside the chat page, so a parent can look something up in the knowledge graph and come back to the same chat,
 * even while an answer is still being written.
 */
export const useChatStore = create((set, get) => {
  const append = (...messages) => set((s) => {
    const next = [...s.messages, ...messages]
    const last = next.at(-1)
    // A new run (or an answer that carries one) is shown in the reasoning panel right away.
    const hasTrace = last.role === 'agent' && (last.content?.reasoning_trace || last.content?.type === 'streaming')
    return { messages: next, ...(hasTrace && { selectedIndex: next.length - 1 }) }
  })
  const appendError = (key) => append({ role: 'agent', content: { type: 'error', reason: i18n.t(key) } })

  return {
    ...EMPTY,

    setDraft: (draft) => set({ draft }),
    saveCard: (index, card) => set((s) => ({ cardDrafts: { ...s.cardDrafts, [index]: card } })),
    selectMessage: (selectedIndex) => set({ selectedIndex }),

    clear: () => {
      run += 1
      closeSource()
      set(EMPTY)
    },

    /**
     * Sends one message and streams the answer into the conversation.
     *   text         what the backend gets (may contain a token prefix)
     *   displayText  what the parent's bubble shows, when it differs
     *   extra        structured answers of a question card: { answers, note }
     *   profileId    the child profile, or null for guest
     */
    send: async (text, { displayText, extra, profileId = null } = {}) => {
      const payload = text.trim()
      if (!payload || get().loading) return
      run += 1
      const mine = run
      const gone = () => mine !== run

      const userMessage = { role: 'user', content: (displayText || payload).trim() }
      append(userMessage)
      set({ loading: true, usageLimit: null, ...(!displayText && { draft: '' }) })

      let { sessionId } = get()
      if (!sessionId) {
        try {
          sessionId = (await chatApi.createSession(profileId)).data.session_id
        } catch (err) {
          console.error('Failed to create session', err)
        }
        if (gone()) return
        if (!sessionId) {
          appendError('chat.errConnect')
          set({ loading: false })
          return
        }
        set({ sessionId })
      }

      // Step 1: register the message to get a request id
      let requestId
      try {
        requestId = (await chatApi.registerMessage(sessionId, payload, profileId, extra)).data.request_id
      } catch (err) {
        if (gone()) return
        const limit = usageLimitOf(err)
        if (limit) {
          // Nothing was sent, so take the bubble back: typed text returns to the box, and a question card stays open
          // with its answers.
          set((s) => ({
            messages: s.messages.filter((m) => m !== userMessage),
            usageLimit: limit,
            loading: false,
            ...(!displayText && { draft: [payload, s.draft].filter(Boolean).join('\n') }),
          }))
          return
        }
        console.error('Failed to register message:', err)
        appendError('chat.errSend')
        set({ loading: false })
        return
      }
      if (gone()) return

      // Streaming placeholder. Its `trace` is what the reasoning panel draws while the agents run; it becomes
      // `reasoning_trace` when the answer replaces the placeholder.
      let trace = { live: startLive(Date.now()), latencies: {} }
      const id = `streaming_${mine}`
      append({ role: 'agent', id, content: { type: 'streaming', trace } })
      const replace = (content, final) => set((s) => ({
        messages: s.messages.map((m) => (m.id === id ? { ...m, ...(final && { id: undefined }), content } : m)),
      }))
      const finish = () => {
        closeSource()
        set({ loading: false })
      }
      // An error keeps the steps that did finish, so the panel shows how far the run got
      const fail = (reason) => {
        replace({
          type: 'error', reason,
          ...(trace.live.rows.length > 0 && { reasoning_trace: { ...trace, live: endLive(trace.live, Date.now()) } }),
        }, true)
        finish()
      }

      // Step 2: open the event stream
      source = chatApi.openStream(requestId, useAuthStore.getState().token)
      source.onmessage = ({ data: raw }) => {
        if (gone()) return
        const { event, data, stage, status, latency_ms, message } = JSON.parse(raw)

        if (event === 'stage_update') {
          trace = { ...trace, live: applyStage(trace.live, { stage, status, data, latency_ms }, Date.now()) }
          if (stage && status === 'done') {
            // The legacy pipeline's panel reads one key per stage
            if (data) trace = { ...trace, [stage]: data }
            if (latency_ms != null) trace = { ...trace, latencies: { ...trace.latencies, [stage]: latency_ms } }
          }
          replace({ type: 'streaming', trace })
        } else if (event === 'final_response') {
          // The live rows stay attached, so the panel keeps them and only adds the conclusion.
          replace({
            ...data,
            reasoning_trace: { ...(data.reasoning_trace || {}), latencies: trace.latencies, live: endLive(trace.live, Date.now()) },
          }, true)
        } else if (event === 'error') {
          fail(message)
        } else if (event === 'done') {
          finish()
        }
        // 'heartbeat' only keeps the connection open
      }
      source.onerror = () => { if (!gone()) fail(i18n.t('chat.errLost')) }
    },
  }
})

/**
 * A conversation belongs to the account that wrote it: signing out, or another account signing in, removes it.
 * Called once by App (not here, because the stores and the API client import each other). Returns the stop function.
 */
export const clearOnAccountChange = () => useAuthStore.subscribe((state, previous) => {
  if (previous.user && state.user?.email !== previous.user.email) useChatStore.getState().clear()
})

/** The trace of the selected answer (or the one being written), and whether its agents are still working. */
export function useSelectedTrace() {
  const content = useChatStore((s) => (s.selectedIndex === null ? null : s.messages[s.selectedIndex]?.content))
  const isStreaming = content?.type === 'streaming'
  return { trace: (isStreaming ? content.trace : content?.reasoning_trace) ?? null, isStreaming }
}
