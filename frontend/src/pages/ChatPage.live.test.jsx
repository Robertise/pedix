import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { MemoryRouter } from 'react-router-dom'
import { setLang } from '../i18n'
import { chatApi } from '../api/client'
import { useAuthStore } from '../store/authStore'
import { useChatStore } from '../store/chatStore'
import ChatPage from './ChatPage'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

const ANSWER = {
  type: 'recommendation', urgency_level: 'soon', parent_message: 'See a doctor within a day.', care_pathway: { care_setting: 'Pediatrician' },
  reasoning_trace: { graph: {
    variant: 'graph', total_ms: 99999, llm_calls: 9, nodes: [{ node: 'safety_gate', ms: 1 }, { node: 'intake', ms: 1 }],
    findings: { 'PO:fd_cough': 'present' }, rules: { fired: ['PO:rule_x'], classifications: [], floor_urgency: 'soon' },
    final: { urgency: 'soon', decided_by: 'reasoner' }, med_alerts: [] } },
}

describe('the reasoning panel while the agents run', () => {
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
    const box = host.querySelector('textarea')
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set.call(box, 'My 3-year-old has a cough')
      box.dispatchEvent(new Event('input', { bubbles: true }))
    })
    await act(async () => host.querySelector('button[aria-label="Send"]').click())
  })
  afterEach(() => { act(() => root.unmount()); host.remove(); vi.restoreAllMocks() })

  const send = (event) => act(() => source.onmessage({ data: JSON.stringify(event) }))
  const step = (stage, status, data, latency_ms) => send({ event: 'stage_update', stage, status, data, latency_ms })
  const panel = () => host.querySelector('aside')
  const rows = () => [...panel().querySelectorAll('[data-testid="agent-timeline"] li')]

  it('is empty at first, fills step by step, and keeps the same rows when the answer arrives', () => {
    expect(rows()).toHaveLength(0)
    expect(panel().textContent).not.toContain('Safety Gate')

    step('safety_gate', 'running')
    expect(rows()).toHaveLength(0)                                // started is not finished: no placeholder row
    expect(panel().textContent).toContain('Checking for emergency red flags')

    step('safety_gate', 'done', { kind: 'deterministic', detail: { red_flag: false } }, 12)
    expect(rows()).toHaveLength(1)
    expect(rows()[0].textContent).toContain('No emergency signs found')
    expect(rows()[0].style.opacity).toBe('0')                     // it rises and fades in, it does not pop up

    send({ event: 'heartbeat' })
    step('intake', 'running')
    step('intake', 'done', { kind: 'llm', llm_calls: 1, detail: { age_days: 1200, present: [], absent: [] } }, 900)
    expect(rows()).toHaveLength(2)
    expect(host.textContent).not.toContain('Why this urgency')

    const first = rows()[0]
    send({ event: 'final_response', data: ANSWER })
    send({ event: 'done' })
    expect(rows()[0]).toBe(first)                                 // same element: nothing is redrawn
    expect(rows()).toHaveLength(2)
    expect(panel().textContent).toContain('Why this urgency')
    expect(host.textContent).toContain('See a doctor within a day.')
    expect(host.textContent).toContain('Pedix took 2 steps')
  })

  it('gives every round of questions its own rows, in the order they happened', () => {
    step('ask_parent', 'done', {}, 0)                             // the reply restarts the paused run
    step('intake', 'done', { kind: 'llm', llm_calls: 1, detail: { age_days: 1200, present: [], absent: [] } }, 900)
    step('interview', 'running')
    expect(panel().textContent).toContain('Checking what is still missing')
    step('interview', 'done', { detail: { round: 2, questions: 2, stop: null } }, 3)
    step('ask_parent', 'done', { detail: { questions: 2 } }, 0)
    const text = rows().map((r) => r.textContent)
    expect(text).toHaveLength(4)
    expect(text[0]).toContain('Your reply was received')
    expect(text[2]).toContain('Interview')
    expect(text[2]).toContain('2 more questions needed')
    expect(text[3]).toContain('Waiting for your answers to 2 questions')
  })

  it('keeps the finished steps when the run fails', () => {
    step('safety_gate', 'done', { detail: { red_flag: false } }, 12)
    send({ event: 'error', message: 'boom' })
    expect(host.textContent).toContain('boom')
    expect(rows()).toHaveLength(1)
  })
})
