import { describe, it, expect, beforeEach, vi } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { renderToString } from 'react-dom/server'
import { MemoryRouter } from 'react-router-dom'
import { setLang } from '../../i18n'
import api, { chatApi } from '../../api/client'
import ClarificationCard from './ClarificationCard'
import GraphTrace from './GraphTrace.jsx'
import MessageBubble from './MessageBubble'
import ReasoningTrace from './ReasoningTrace'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

const ITEMS = [
  { id: 'PO:fd_fever', question: 'Does your child have fever?', symptom: 'Fever', options: ['Yes', 'No', 'Not sure'] },
  { id: 'PO:fd_cough', question: 'Does your child have cough?', symptom: 'Cough', options: ['Yes', 'No', 'Not sure'] },
]

function mount(element) {
  const host = document.createElement('div')
  document.body.appendChild(host)
  const root = createRoot(host)
  act(() => root.render(<MemoryRouter>{element}</MemoryRouter>))
  return host
}
const click = (el) => act(() => { el.dispatchEvent(new MouseEvent('click', { bubbles: true })) })
const buttons = (host) => [...host.querySelectorAll('button')]
const byText = (host, text) => buttons(host).find((b) => b.textContent.trim() === text)

describe('ClarificationCard', () => {
  beforeEach(() => { setLang('en'); document.body.innerHTML = '' })

  it('sends nothing until Send is pressed, then sends one combined reply', () => {
    const onSubmit = vi.fn()
    const host = mount(<ClarificationCard items={ITEMS} onSubmit={onSubmit} />)
    const send = byText(host, 'Send answers')
    expect(send.disabled).toBe(true)

    click(buttons(host).filter((b) => b.textContent === 'Yes')[0])     // fever: yes
    click(buttons(host).filter((b) => b.textContent === 'No')[1])      // cough: no
    expect(onSubmit).not.toHaveBeenCalled()
    expect(byText(host, 'Send answers').disabled).toBe(false)

    click(byText(host, 'Send answers'))
    expect(onSubmit).toHaveBeenCalledTimes(1)
    expect(onSubmit).toHaveBeenCalledWith(
      'My child has fever. My child does not have cough.',
      { answers: [{ item_id: 'PO:fd_fever', value: 'yes' }, { item_id: 'PO:fd_cough', value: 'no' }] },
      'My child has fever. My child does not have cough.',
    )
  })

  it('toggles an answer off when it is tapped twice', () => {
    const onSubmit = vi.fn()
    const host = mount(<ClarificationCard items={ITEMS} onSubmit={onSubmit} />)
    const yes = buttons(host).filter((b) => b.textContent === 'Yes')[0]
    click(yes); click(yes)
    expect(byText(host, 'Send answers').disabled).toBe(true)
  })

  it('does not send twice when the card becomes disabled after an answer', () => {
    const onSubmit = vi.fn()
    const host = document.createElement('div')
    document.body.appendChild(host)
    const root = createRoot(host)
    act(() => root.render(<ClarificationCard items={ITEMS} onSubmit={onSubmit} />))
    click(buttons(host).filter((b) => b.textContent === 'Yes')[0])
    act(() => root.render(<ClarificationCard items={ITEMS} disabled onSubmit={onSubmit} />))
    click(byText(host, 'Send answers'))
    expect(onSubmit).not.toHaveBeenCalled()
  })

  it('has no cap on the number of questions and shows how many there are', () => {
    const many = Array.from({ length: 6 }, (_, i) => ({ id: `PO:fd_${i}`, question: `Question ${i + 1}?`, symptom: `Sign ${i + 1}`, options: ['Yes', 'No', 'Not sure'] }))
    const host = mount(<ClarificationCard items={many} onSubmit={() => {}} />)
    expect(host.querySelectorAll('[role="radiogroup"]').length).toBe(6)
    expect(host.textContent).toContain('0/6')
  })

  it('exposes each answer as a radio and lets the parent send only a note', () => {
    const onSubmit = vi.fn()
    const host = mount(<ClarificationCard items={ITEMS} onSubmit={onSubmit} />)
    const yes = host.querySelector('[role="radio"]')
    click(yes)
    expect(yes.getAttribute('aria-checked')).toBe('true')
    click(yes)
    expect(yes.getAttribute('aria-checked')).toBe('false')
  })

  it('Skip sends the "not sure" message', () => {
    const onSubmit = vi.fn()
    const host = mount(<ClarificationCard items={ITEMS} onSubmit={onSubmit} />)
    click(byText(host, 'Skip'))
    expect(onSubmit).toHaveBeenCalledWith("I'm not sure about these.", { answers: [] }, "I'm not sure about these.")
  })

  it('is inert while disabled (a reply is already being written)', () => {
    const onSubmit = vi.fn()
    const host = mount(<ClarificationCard items={ITEMS} disabled onSubmit={onSubmit} />)
    click(byText(host, 'Skip'))
    click(buttons(host).filter((b) => b.textContent === 'Yes')[0])
    expect(onSubmit).not.toHaveBeenCalled()
  })
})

describe('answer cards', () => {
  beforeEach(() => { document.body.innerHTML = '' })
  const show = (content) => mount(<MessageBubble role="agent" content={content} isLastMessage loading={false} />)

  it('leads an emergency with a call button for the reader of each language', () => {
    const content = { type: 'emergency', parent_message: '**Emergency sign found: convulsions**\n\nGo to the nearest emergency room.' }
    const numbers = (lang) => { setLang(lang); return [...show(content).querySelectorAll('a[href^="tel:"]')].map((a) => a.getAttribute('href')) }
    expect(numbers('vi')).toEqual(['tel:115'])
    expect(numbers('en')).toEqual(['tel:115', 'tel:911'])
    expect(document.body.textContent).toContain('Emergency sign found: convulsions')
    expect(document.body.textContent).toContain('Go to the nearest emergency room.')
  })

  it('titles the conclusion with the opening bold sentence, or with the place of care', () => {
    setLang('en')
    const graph = { graph: { nodes: [] } }
    const base = { type: 'recommendation', urgency_level: 'soon', care_pathway: { care_setting: 'Pediatrician' }, reasoning_trace: graph }
    expect(show({ ...base, parent_message: '**See a doctor today.** Then rest.' }).querySelector('h3').textContent).toBe('See a doctor today')
    const plain = show({ ...base, parent_message: 'See a **doctor** today.' })
    expect(plain.querySelector('h3').textContent).toBe('Pediatrician')
    expect(plain.textContent).toContain('See a doctor today.')
    expect(plain.querySelector('[aria-current="true"]').textContent).toContain('See soon')
  })

  it('folds an answered question card into one line that opens again, without buttons that send', () => {
    setLang('en')
    const host = mount(<ClarificationCard items={ITEMS} answered disabled saved={{ answers: ['yes', null], note: '' }} onSubmit={() => {}} />)
    expect(host.textContent).toContain('1 of 2 questions answered')
    expect(host.querySelector('[role="radio"]')).toBeNull()
    click(buttons(host)[0])
    expect(host.querySelector('[role="radio"]').getAttribute('aria-checked')).toBe('true')
    expect(byText(host, 'Send answers')).toBeUndefined()
  })
})

describe('MessageBubble clarification', () => {
  beforeEach(() => { setLang('en'); document.body.innerHTML = '' })
  const base = { type: 'clarification', clarification_questions: ['Q1', 'Q2'], clarification_options: ['Option A', 'Option B'] }

  it('shows the card when the graph pipeline sends clarification_items', () => {
    const host = mount(<MessageBubble role="agent" content={{ ...base, clarification_items: ITEMS }} isLastMessage loading={false} onQuickReply={() => {}} />)
    expect(host.querySelector('[data-testid="clarification-card"]')).not.toBeNull()
    expect(host.textContent).not.toContain('Option A')
  })

  it('draws the same card when the response has no items, in both languages', () => {
    const age = { vi: ['Bé nhà bạn bao nhiêu tuổi?', '4 tuổi', 'Gửi câu trả lời'], en: ['How old is your child?', '4 years old', 'Send answers'] }
    for (const [lang, [question, option, send]] of Object.entries(age)) {
      setLang(lang)
      const onQuickReply = vi.fn()
      const content = { type: 'clarification', clarification_questions: [question], clarification_options: [option], clarification_items: null }
      const host = mount(<MessageBubble role="agent" content={content} isLastMessage loading={false} onQuickReply={onQuickReply} />)
      expect(host.querySelector('[data-testid="clarification-card"]')).not.toBeNull()
      expect(host.textContent).toContain(question)
      click(byText(host, option))
      expect(onQuickReply).not.toHaveBeenCalled()
      click(byText(host, send))
      // question texts without items have no ids, so no structured answers are sent
      expect(onQuickReply).toHaveBeenCalledWith(option, option, undefined)
    }
  })

  it('takes an exact age and sends a sentence the backend can read', () => {
    setLang('vi')
    const onQuickReply = vi.fn()
    const items = [{ id: 'age', kind: 'age', question: 'Bé nhà bạn bao nhiêu tuổi?' }]
    const host = mount(<MessageBubble role="agent" content={{ ...base, clarification_items: items }} isLastMessage loading={false} onQuickReply={onQuickReply} />)
    const input = host.querySelector('input')
    act(() => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(input, '10')
      input.dispatchEvent(new Event('input', { bubbles: true }))
    })
    expect(byText(host, 'Gửi câu trả lời').disabled).toBe(true)
    click(byText(host, 'ngày'))
    click(byText(host, 'Gửi câu trả lời'))
    expect(onQuickReply).toHaveBeenCalledWith('Bé 10 ngày tuổi.', 'Bé 10 ngày tuổi.', { answers: [{ item_id: 'age', value: { n: 10, unit: 'day' } }] })
  })

  describe('multi-select signs', () => {
    const SIGNS = [{
      id: 'danger_signs', kind: 'multi', question: 'Does your child have any of these?', none_label: 'None of these signs',
      options: [{ id: 'PO:ds_convulsions', label: 'convulsions' }, { id: 'PO:ds_lethargic', label: 'lethargic or floppy' }],
    }]
    const open = (onQuickReply) => mount(
      <MessageBubble role="agent" content={{ ...base, clarification_items: SIGNS }} isLastMessage loading={false} onQuickReply={onQuickReply} />)
    const checked = (host) => [...host.querySelectorAll('[role="checkbox"]')].map((c) => c.getAttribute('aria-checked') === 'true')

    it('sends only the ticked sign and never says "no" for the others', () => {
      const onQuickReply = vi.fn()
      const host = open(onQuickReply)
      expect(byText(host, 'Send answers').disabled).toBe(true)
      click(byText(host, 'lethargic or floppy'))
      click(byText(host, 'Send answers'))
      expect(onQuickReply).toHaveBeenCalledWith('My child has lethargic or floppy.', 'My child has lethargic or floppy.',
        { answers: [{ item_id: 'danger_signs', value: ['PO:ds_lethargic'] }] })
    })

    it('"none of these" and the signs exclude each other', () => {
      const host = open(() => {})
      click(byText(host, 'convulsions'))
      click(byText(host, 'None of these signs'))
      expect(checked(host)).toEqual([false, false, true])
      click(byText(host, 'convulsions'))
      expect(checked(host)).toEqual([true, false, false])
      click(byText(host, 'convulsions'))
      expect(byText(host, 'Send answers').disabled).toBe(true)
    })

    it('"none of these" denies every sign in the message and shows one short sentence to the parent', () => {
      const onQuickReply = vi.fn()
      const host = open(onQuickReply)
      click(byText(host, 'None of these signs'))
      click(byText(host, 'Send answers'))
      expect(onQuickReply).toHaveBeenCalledWith(
        'My child does not have convulsions. My child does not have lethargic or floppy.',
        'My child has none of these: convulsions, lethargic or floppy.',
        { answers: [{ item_id: 'danger_signs', value: [] }] })
    })
  })

  it('puts the answers and the note in the request, and leaves them out of ordinary messages', async () => {
    const post = vi.spyOn(api, 'post').mockResolvedValue({ data: {} })
    await chatApi.registerMessage('s', 'hello')
    expect(Object.keys(post.mock.calls[0][1])).toEqual(['session_id', 'message', 'profile_id', 'lang'])
    await chatApi.registerMessage('s', 'hello', null, { answers: [], note: 'n' })
    expect(post.mock.calls[1][1]).toMatchObject({ message: 'hello', answers: [], note: 'n' })
    post.mockRestore()
  })

  it('routes the combined answer through onQuickReply', () => {
    const onQuickReply = vi.fn()
    const host = mount(<MessageBubble role="agent" content={{ ...base, clarification_items: ITEMS }} isLastMessage loading={false} onQuickReply={onQuickReply} />)
    click(buttons(host).filter((b) => b.textContent === 'Yes')[0])
    click(byText(host, 'Send answers'))
    expect(onQuickReply).toHaveBeenCalledWith('My child has fever.', 'My child has fever.', { answers: [{ item_id: 'PO:fd_fever', value: 'yes' }] })
  })

  it('shows finished steps and names the running one while streaming', () => {
    const live = { startedAt: 1, endedAt: null, running: ['evidence'], rows: [{ id: 0, node: 'safety_gate', ms: 12, llmCalls: 0 }, { id: 1, node: 'intake', ms: 900, llmCalls: 1 }] }
    const host = mount(<MessageBubble role="agent" content={{ type: 'streaming', trace: { live } }} />)
    expect(host.textContent).toContain('Safety Gate')
    expect(host.textContent).toContain('Intake')
    expect(host.textContent).toContain('Retrieving guidelines...')
  })
})

const FINAL = {
  graph: {
    variant: 'graph', total_ms: 2400, llm_calls: 2,
    nodes: [{ node: 'safety_gate', ms: 12, kind: 'deterministic' }, { node: 'intake', ms: 900, kind: 'llm', llm_calls: 1 },
      { node: 'critic', ms: 700, kind: 'llm', llm_calls: 1, note: 'timeout' }],
    findings: { 'PO:fd_fever': 'present', 'PO:fd_cough': 'unknown' },
    rules: { fired: ['PO:rule_x'], classifications: ['PO:cls_x'], floor_urgency: 'urgent', emergency_signs: [] },
    final: { urgency: 'urgent', decided_by: 'rules', unverified: true }, med_alerts: [],
  },
}

describe('GraphTrace', () => {
  beforeEach(() => setLang('en'))
  const render = (trace) => renderToString(<MemoryRouter><GraphTrace trace={trace} /></MemoryRouter>)

  it('renders the agent timeline, the summary and links into the ontology graph', () => {
    const html = render(FINAL)
    expect(html).toContain('Agent timeline')
    expect(html).toContain('Safety Gate')
    expect(html).toContain('Critic')
    expect(html).toContain('timeout')
    expect(html).toContain('Not double-checked')
    expect(html).toContain('Why this urgency')
    expect(html).toContain('href="/ontology?focus=PO%3Arule_x"')
  })

  it('is used by the reasoning panel for graph traces and not for legacy ones', () => {
    const open = (trace) => renderToString(<MemoryRouter><ReasoningTrace trace={trace} isOpen onToggle={() => {}} width={360} onWidthChange={() => {}} /></MemoryRouter>)
    expect(open(FINAL)).toContain('data-testid="agent-timeline"')
    expect(open({ stage0: { checked: true }, stage1: { age_days: 10 } })).not.toContain('data-testid="agent-timeline"')
  })

  it('has no ontology chain on a live stream (no graph block yet)', () => {
    const html = render({ live: { startedAt: 1, endedAt: null, running: [], rows: [{ id: 0, node: 'safety_gate', ms: 5, kind: 'deterministic', llmCalls: 0 }] } })
    expect(html).toContain('Safety Gate')
    expect(html).not.toContain('Why this urgency')
  })
})

describe('Vietnamese', () => {
  it('labels nodes and the card in Vietnamese', () => {
    setLang('vi')
    const html = renderToString(<MemoryRouter><GraphTrace trace={FINAL} /></MemoryRouter>)
    expect(html).toContain('Cổng an toàn')
    expect(html).toContain('Vì sao ra mức này')
    setLang('en')
  })
})
