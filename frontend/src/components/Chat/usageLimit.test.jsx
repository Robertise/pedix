import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { MemoryRouter } from 'react-router-dom'
import { setLang } from '../../i18n'
import { chatApi } from '../../api/client'
import { useAppStore } from '../../store/appStore'
import { useAuthStore } from '../../store/authStore'
import { useChatStore } from '../../store/chatStore'
import ChatPage from '../../pages/ChatPage'
import { formatReset, usageLimitOf } from './usageLimit'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

const refusal = (scope, retry_after = null, resets_at = null) =>
  ({ response: { status: 429, data: { detail: { code: 'usage_limit', scope, retry_after, resets_at, message: 'x' } } } })

describe('usageLimitOf', () => {
  it('reads the limit from the refusal', () => {
    expect(usageLimitOf(refusal('minute', 12, '2026-12-22T05:00:12+00:00')))
      .toEqual({ scope: 'minute', seconds: 12, resetsAt: '2026-12-22T05:00:12+00:00' })
    expect(usageLimitOf(refusal('hour')).scope).toBe('other')       // a scope added later still gets a message
  })
  it('ignores every other failure, also a 429 from Nginx', () => {
    expect(usageLimitOf(new Error('Network Error'))).toBeNull()
    expect(usageLimitOf({ response: { status: 500, data: { detail: 'x' } } })).toBeNull()
    expect(usageLimitOf({ response: { status: 429, data: '<html>429</html>' } })).toBeNull()
  })
})

describe('formatReset', () => {
  const at = new Date(2026, 11, 23, 7, 0)                             // local time, so any time zone gives the same text
  it('gives the local time, with the date only when it is another day', () => {
    expect(formatReset(at.toISOString(), 'vi', new Date(2026, 11, 23, 1, 0))).toBe('07:00')
    expect(formatReset(at.toISOString(), 'vi', new Date(2026, 11, 22, 20, 0))).toMatch(/07:00.*23\/12/)
    expect(formatReset(at.toISOString(), 'en', new Date(2026, 11, 22, 20, 0))).toMatch(/Dec 23.*07:00/)
  })
  it('gives nothing without a valid time', () => {
    expect(formatReset(null, 'en')).toBeNull()
    expect(formatReset('soon', 'en')).toBeNull()
  })
})

describe('a refused message in the chat', () => {
  let host, root, source
  beforeEach(async () => {
    setLang('en')
    useChatStore.getState().clear()
    globalThis.fetch = vi.fn(() => Promise.resolve({ ok: true, json: () => Promise.resolve({ nodes: [] }) }))
    useAuthStore.setState({ user: { email: 'a' }, token: 'x' })
    vi.spyOn(chatApi, 'createSession').mockResolvedValue({ data: { session_id: 's' } })
    vi.spyOn(chatApi, 'registerMessage').mockResolvedValue({ data: { request_id: 'r' } })
    vi.spyOn(chatApi, 'openStream').mockImplementation(() => { source = { close: vi.fn() }; return source })
    host = document.createElement('div')
    document.body.appendChild(host)
    root = createRoot(host)
    await act(async () => root.render(<MemoryRouter><ChatPage /></MemoryRouter>))
  })
  afterEach(() => { act(() => root.unmount()); host.remove(); vi.restoreAllMocks() })

  const box = () => host.querySelector('textarea[aria-label]')
  const button = (name) => [...host.querySelectorAll('button')].find((b) => b.textContent.includes(name) || b.getAttribute('aria-label') === name)
  const type = (text) => act(async () => {
    Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set.call(box(), text)
    box().dispatchEvent(new Event('input', { bubbles: true }))
  })
  const send = async (text) => { await type(text); await act(async () => button('Send').click()) }

  it('says which limit it is and when to try again, and puts the text back in the box', async () => {
    chatApi.registerMessage.mockRejectedValueOnce(refusal('user_day', 3600, '2026-12-24T00:00:00+00:00'))
    await send('My son has a cough')
    const notice = host.querySelector('[role="alert"]').textContent
    expect(notice).toContain('You have used all your messages for today')
    expect(notice).toContain('You can chat again from')
    expect(notice).toContain('115 in Vietnam, 911 in the US')
    expect(host.textContent).not.toContain('Something went wrong')
    expect(box().value).toBe('My son has a cough')
    expect(chatApi.openStream).not.toHaveBeenCalled()

    await act(async () => button('Send').click())                    // allowed now: the notice goes away
    expect(host.querySelector('[role="alert"]')).toBeNull()
    expect(chatApi.openStream).toHaveBeenCalledTimes(1)
  })

  it('counts the seconds of the per-minute limit, and speaks Vietnamese', async () => {
    chatApi.registerMessage.mockRejectedValueOnce(refusal('minute', 12, '2026-12-22T05:00:12+00:00'))
    await send('hi')
    expect(host.querySelector('[role="alert"]').textContent).toContain('Try again in 12 seconds.')
    await act(async () => setLang('vi'))
    expect(host.querySelector('[role="alert"]').textContent).toContain('Vui lòng thử lại sau 12 giây.')
  })

  it('offers a new chat when this one is full', async () => {
    chatApi.registerMessage.mockRejectedValueOnce(refusal('session'))
    await send('hi')
    const before = useAppStore.getState().chatResetKey
    await act(async () => button('New chat').click())
    expect(useAppStore.getState().chatResetKey).toBe(before + 1)
  })

  it('keeps a question card open with its answers', async () => {
    await send('My son has a fever')
    const clarification = { type: 'clarification', clarification_items: [{ id: 'a', kind: 'yes_no', question: 'Is there a rash?' }], reasoning_trace: {} }
    act(() => source.onmessage({ data: JSON.stringify({ event: 'final_response', data: clarification }) }))
    act(() => source.onmessage({ data: JSON.stringify({ event: 'done' }) }))
    const yes = () => host.querySelector('[data-testid="clarification-card"] [role="radio"]')
    await act(async () => yes().click())

    chatApi.registerMessage.mockRejectedValueOnce(refusal('busy', 5))
    await act(async () => button('Send answers').click())
    expect(host.querySelector('[role="alert"]').textContent).toContain('still being answered')
    expect(yes().getAttribute('aria-checked')).toBe('true')
    expect(yes().disabled).toBe(false)
    expect(box().value).toBe('')                                      // the card's wording does not land in the box
  })

  it('still shows the usual error for any other failure', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    chatApi.registerMessage.mockRejectedValueOnce(new Error('boom'))
    await send('hi')
    expect(host.textContent).toContain('Failed to send message')
  })
})
