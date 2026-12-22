import { describe, it, expect } from 'vitest'
import { isGraphTrace, timelineRows, barWidths, chainOf, composeReply, hasAnswer, formatMs, GRAPH_NODE_ORDER, isIncomplete, structuredAnswers, toCardItems } from './graphTrace'

const t = (key, vars = {}) => {
  const table = {
    'chat.clarifyYes': 'My child has {{symptom}}.',
    'chat.clarifyNo': 'My child does not have {{symptom}}.',
    'chat.clarifySkipMessage': "I don't know.",
    'chat.clarifyAgeReply.year': '{{count}} years old.',
    'chat.clarifyAgeReply.month': '{{count}} months old.',
    'chat.clarifyAgeReply.day': '{{count}} days old.',
  }
  return (table[key] || key).replace(/{{(\w+)}}/g, (_, k) => vars[k])
}

const final = {
  graph: {
    variant: 'graph', total_ms: 1200.5, llm_calls: 3,
    nodes: [
      { node: 'safety_gate', ms: 10, kind: 'deterministic' },
      { node: 'intake', ms: 800, kind: 'llm', llm_calls: 1 },
      { node: 'critic', ms: 400, kind: 'llm', llm_calls: 1, note: 'timeout' },
    ],
    findings: { 'PO:fd_fever': 'present', 'PO:fd_cough': 'unknown', 'PO:fd_rash': 'absent' },
    rules: { fired: ['PO:rule_a'], classifications: ['PO:cls_x'], floor_urgency: 'urgent', emergency_signs: [] },
    final: { urgency: 'urgent', decided_by: 'rules', unverified: false },
    med_alerts: [],
  },
}

describe('graph trace', () => {
  it('recognises graph traces, final and live', () => {
    expect(isGraphTrace(final)).toBe(true)
    expect(isGraphTrace({ live: { rows: [{ node: 'intake' }] } })).toBe(true)
    expect(isGraphTrace({ live: { rows: [] } })).toBe(false)
    expect(isGraphTrace({ stage0: {}, stage1: {} })).toBe(false)
    expect(isGraphTrace(null)).toBe(false)
  })
  it('builds the timeline from the final trace in arrival order', () => {
    const rows = timelineRows(final)
    expect(rows.map((r) => r.node)).toEqual(['safety_gate', 'intake', 'critic'])
    expect(rows[2].note).toBe('timeout')
    expect(rows[1].llmCalls).toBe(1)
  })
  it('keeps the live rows of this turn, also after the answer arrived', () => {
    const rows = timelineRows({
      ...final,
      live: { rows: [{ node: 'safety_gate', ms: 12 }, { node: 'triage_rules', ms: 30, urgency: 'urgent' }] },
    })
    expect(rows.map((r) => r.node)).toEqual(['safety_gate', 'triage_rules'])
    expect(rows[1].urgency).toBe('urgent')
    expect(rows[0].ms).toBe(12)
    expect(timelineRows({ live: { rows: [] } })).toEqual([])
  })
  it('scales bars to the slowest node', () => {
    expect(barWidths([{ ms: 10 }, { ms: 800 }, { ms: null }])).toEqual([3, 100, 0])
  })
  it('summarises what the ontology contributed', () => {
    const c = chainOf(final)
    expect(c.present).toEqual(['PO:fd_fever'])
    expect(c.unknownCount).toBe(1)
    expect(c.rules).toEqual(['PO:rule_a'])
    expect(c.urgency).toBe('urgent')
    expect(c.decidedBy).toBe('rules')
    expect(chainOf({ stage1: {} })).toBeNull()
  })
  it('every node the backend can emit has a place in the order', () => {
    for (const n of ['safety_gate', 'intake', 'interview', 'ask_parent', 'triage_rules', 'evidence', 'med_safety', 'decide', 'reasoner', 'critic', 'communicator']) {
      expect(GRAPH_NODE_ORDER).toContain(n)
    }
  })
  it('formats milliseconds', () => {
    expect(formatMs(850)).toBe('850ms')
    expect(formatMs(1500)).toBe('1.5s')
    expect(formatMs(null)).toBe('')
    expect(formatMs(0)).toBe('<1ms')
  })
})

describe('clarification reply', () => {
  const items = [
    { id: 'PO:fd_fever', question: 'Does your child have fever?', symptom: 'Fever', options: ['Yes', 'No', 'Not sure'] },
    { id: 'PO:fd_cough', question: 'Does your child have cough?', symptom: 'Cough', options: ['Yes', 'No', 'Not sure'] },
    { id: 'PO:fd_rash', question: 'Does your child have a rash?', options: ['Yes', 'No', 'Not sure'] },
  ]
  it('writes yes and no as sentences the matcher can read; unsure adds nothing', () => {
    const text = composeReply(items, ['yes', 'no', 'unsure'], '', t)
    expect(text).toBe('My child has fever. My child does not have cough.')
  })
  it('falls back to the question text when the item has no symptom label', () => {
    expect(composeReply(items, [null, null, 'yes'], '', t)).toBe('Does your child have a rash? Yes.')
  })
  it('adds free text and a skip message when nothing is answered', () => {
    expect(composeReply(items, [null, null, null], 'It started last night', t)).toBe('It started last night')
    expect(composeReply(items, [null, null, null], '', t)).toBe("I don't know.")
  })
  it('knows whether anything was answered', () => {
    expect(hasAnswer(items, [null, null, null], '')).toBe(false)
    expect(hasAnswer(items, ['unsure', null, null], '')).toBe(true)
    expect(hasAnswer(items, [null, null, null], ' hi ')).toBe(true)
  })
  it('needs both the number and the unit before an age counts as an answer', () => {
    const age = [{ id: 'age', kind: 'age', question: 'How old is your child?' }]
    expect(hasAnswer(age, [{ value: '3', unit: null }], '')).toBe(false)
    expect(hasAnswer(age, [{ value: '', unit: 'year' }], '')).toBe(false)
    expect(hasAnswer(age, [{ value: '0', unit: 'year' }], '')).toBe(false)
    expect(hasAnswer(age, [{ value: '3', unit: 'year' }], '')).toBe(true)
  })
  it('flags a half-filled age, even next to a note, but not an untouched one', () => {
    const age = [{ id: 'age', kind: 'age', question: 'How old is your child?' }]
    expect(isIncomplete(age, [{ value: '3', unit: null }])).toBe(true)
    expect(isIncomplete(age, [{ value: '', unit: 'year' }])).toBe(true)
    expect(isIncomplete(age, [null])).toBe(false)
    expect(isIncomplete(age, [{ value: '3', unit: 'year' }])).toBe(false)
  })
  it('writes a decimal age in the smaller unit, and keeps the exact number in the data', () => {
    const age = [{ id: 'age', kind: 'age', question: 'How old is your child?' }]
    const cases = [['2.5', 'year', '30 months old.', 2.5], ['1,5', 'month', '45 days old.', 1.5], ['0.5', 'year', '6 months old.', 0.5], ['4', 'year', '4 years old.', 4]]
    for (const [value, unit, text, n] of cases) {
      expect(composeReply(age, [{ value, unit }], '', t)).toBe(text)
      expect(structuredAnswers(age, [{ value, unit }])).toEqual([{ item_id: 'age', value: { n, unit } }])
    }
    for (const value of ['2.', '.', '1.2.3', '2.5']) expect(isIncomplete(age, [{ value, unit: 'day' }])).toBe(true)
  })
  it('leaves untouched items out of the data, so they stay unknown', () => {
    const mixed = [items[0], { id: 'c', kind: 'choice', question: 'How long?', options: ['1 day', '3 days'] },
      { id: 'm', kind: 'multi', question: 'Any of these?', options: [{ id: 'PO:a', label: 'a' }] }]
    expect(structuredAnswers(mixed, [null, null, null])).toEqual([])
    expect(structuredAnswers(mixed, ['unsure', '3 days', { ids: [], none: false }]))
      .toEqual([{ item_id: 'PO:fd_fever', value: 'unsure' }, { item_id: 'c', value: 1 }])
  })
  it('sends a single choice as the bare option, and names the question when there are several items', () => {
    const choice = { id: 'c', kind: 'choice', question: 'How long?', options: ['1 day', '3 days'] }
    expect(composeReply([choice], ['3 days'], '', t)).toBe('3 days')
    expect(composeReply([choice], ['3 days'], 'on and off', t)).toBe('3 days. on and off')
    expect(composeReply([choice, items[0]], ['3 days', 'yes'], '', t)).toBe('How long? 3 days. My child has fever.')
  })
  it('turns a response without structured items into one choice item', () => {
    expect(toCardItems({ clarification_questions: ['How old?'], clarification_options: ['2 months', '4 years'] }))
      .toEqual([{ id: 'choice', kind: 'choice', question: 'How old?', options: ['2 months', '4 years'] }])
    expect(toCardItems({ clarification_items: items, clarification_questions: ['x'] })).toBe(items)
    expect(toCardItems({})).toEqual([])
  })
})
