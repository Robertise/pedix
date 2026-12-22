// One finished run, recorded from the real agent graph (rules, routing and interview are real; the model replies were scripted
// and take their median time from the evaluation). An 8-month-old with a fever, a cough and fast breathing.
// Shortened: the medicine check and the "decide" step found nothing to report and are left out.
const rule = (node, ms, detail, urgency = null) => ({ node, ms, kind: 'deterministic', llmCalls: 0, note: null, urgency, detail })
const model = (node, ms, detail) => ({ node, ms, kind: 'llm', llmCalls: 1, note: null, urgency: null, detail })

const ROWS = [
  rule('safety_gate', 28, { red_flag: false }),
  model('intake', 1292, { age_days: 240, present: ['PO:fd_cough', 'PO:fd_fast_breathing', 'PO:fd_fever'], absent: [] }),
  rule('interview', 33, { round: 2, questions: 0, stop: 'enough' }),
  rule('triage_rules', 8, { fired: 1, floor: 'soon' }, 'soon'),
  rule('evidence', 1602, { passages: 3, sources: ['WHO'] }),
  model('reasoner', 1101, { confidence: 'high', failed: false }),
  model('communicator', 3153, { delegated: false }),
]
const TOTAL_MS = 7264
const STEP_MS = 420

const GRAPH = {
  variant: 'graph', total_ms: TOTAL_MS, llm_calls: 3,
  findings: { 'PO:fd_fever': 'present', 'PO:fd_cough': 'present', 'PO:fd_fast_breathing': 'present' },
  rules: { fired: ['PO:rule_c_b2_fast_breathing'], classifications: ['PO:cls_c_b2_pneumonia_fast_breathing'], floor_urgency: 'soon' },
  final: { urgency: 'soon', decided_by: 'reasoner' },
}

/** The run as the reasoning panel expects it. With `now` its steps rise one after the other; without, they are simply there. */
export const sampleTrace = (now = null) => ({
  graph: GRAPH,
  live: {
    running: [],
    rows: ROWS.map((row, id) => ({ ...row, id, at: now, delay: id * STEP_MS })),
    startedAt: (now ?? TOTAL_MS) - TOTAL_MS, endedAt: now ?? TOTAL_MS, endDelay: ROWS.length * STEP_MS,
  },
})
