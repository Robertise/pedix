import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { chatApi } from '../api/client'
import { useAuthStore } from './authStore'
import { clearOnAccountChange, useChatStore } from './chatStore'

const chat = () => useChatStore.getState()

describe('the conversation store', () => {
  let source, stop
  beforeEach(() => {
    useAuthStore.setState({ user: { email: 'a' }, token: 'x' })
    chat().clear()
    stop = clearOnAccountChange()
    vi.spyOn(chatApi, 'createSession').mockResolvedValue({ data: { session_id: 's' } })
    vi.spyOn(chatApi, 'registerMessage').mockResolvedValue({ data: { request_id: 'r' } })
    vi.spyOn(chatApi, 'openStream').mockImplementation(() => { source = { close: vi.fn() }; return source })
  })
  afterEach(() => { stop(); vi.restoreAllMocks() })
  const receive = (event) => source.onmessage({ data: JSON.stringify(event) })

  it('keeps receiving the answer without any page open, and selects its steps', async () => {
    await chat().send('My son has a cough')
    receive({ event: 'stage_update', stage: 'safety_gate', status: 'done', data: {}, latency_ms: 3 })
    receive({ event: 'final_response', data: { type: 'greeting', parent_message: 'Hi' } })
    receive({ event: 'done' })
    expect(chat().messages.map((m) => m.content.type ?? m.content)).toEqual(['My son has a cough', 'greeting'])
    expect(chat().messages[1].content.reasoning_trace.live.rows).toHaveLength(1)
    expect(chat()).toMatchObject({ loading: false, selectedIndex: 1, sessionId: 's' })
    expect(source.close).toHaveBeenCalled()
  })

  it('a cleared conversation closes its stream and ignores what still arrives for it', async () => {
    await chat().send('first')
    const old = source
    chat().clear()
    expect(old.close).toHaveBeenCalled()
    old.onmessage({ data: JSON.stringify({ event: 'final_response', data: { type: 'greeting' } }) })
    old.onerror()
    expect(chat()).toMatchObject({ messages: [], loading: false, sessionId: null })

    let answer
    chatApi.registerMessage.mockReturnValueOnce(new Promise((resolve) => { answer = resolve }))
    const sending = chat().send('second')
    await Promise.resolve(); await Promise.resolve()
    chat().clear()
    answer({ data: { request_id: 'late' } })
    await sending
    expect(chat().messages).toEqual([])
    expect(chatApi.openStream).toHaveBeenCalledTimes(1)
  })

  it('is removed when the account signs out, and never written to storage', async () => {
    await chat().send('private words')
    expect(JSON.stringify(localStorage)).not.toContain('private words')
    useAuthStore.setState({ token: 'refreshed' })
    expect(chat().messages.length).toBeGreaterThan(0)
    useAuthStore.setState({ user: null, token: null })
    expect(chat()).toMatchObject({ messages: [], sessionId: null })
  })
})
