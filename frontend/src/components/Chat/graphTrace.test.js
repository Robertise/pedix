import { describe, it, expect } from 'vitest'
import { isGraphTrace, timelineRows, barWidths, chainOf, composeReply, hasAnswer, formatMs, GRAPH_NODE_ORDER } from './graphTrace'

const t = (key, vars = {}) => {
  const table = {
    'chat.clarifyYes': 'My child has {{symptom}}.',
    'chat.clarifyNo': 'My child does not have {{symptom}}.',
    'chat.clarifySkipMessage': "I don't know.",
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
    expect(isGraphTrace({ intake: { kind: 'llm' } })).toBe(true)
    expect(isGraphTrace({ stage0: {}, stage1: {} })).toBe(false)
    expect(isGraphTrace(null)).toBe(false)
  })
  it('builds the timeline from the final trace in arrival order', () => {
    const rows = timelineRows(final)
    expect(rows.map((r) => r.node)).toEqual(['safety_gate', 'intake', 'critic'])
    expect(rows[2].note).toBe('timeout')
    expect(rows[1].llmCalls).toBe(1)
  })
  it('builds the timeline from live stream keys in graph order', () => {
    const rows = timelineRows({
      triage_rules: { kind: 'deterministic', urgency: 'urgent' }, safety_gate: { kind: 'deterministic' },
      latencies: { safety_gate: 12, triage_rules: 30 },
    })
    expect(rows.map((r) => r.node)).toEqual(['safety_gate', 'triage_rules'])
    expect(rows[1].urgency).toBe('urgent')
    expect(rows[0].ms).toBe(12)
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
    for (const n of ['safety_gate', 'intake', 'ask_parent', 'triage_rules', 'evidence', 'med_safety', 'decide', 'reasoner', 'critic', 'communicator']) {
      expect(GRAPH_NODE_ORDER).toContain(n)
    }
  })
  it('formats milliseconds', () => {
    expect(formatMs(850)).toBe('850ms')
    expect(formatMs(1500)).toBe('1.5s')
    expect(formatMs(null)).toBe('')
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
    expect(hasAnswer([null, null], '')).toBe(false)
    expect(hasAnswer(['unsure', null], '')).toBe(true)
    expect(hasAnswer([null], ' hi ')).toBe(true)
  })
})
