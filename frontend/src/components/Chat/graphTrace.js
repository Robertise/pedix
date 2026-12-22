// Pure logic for the graph pipeline's reasoning trace and clarification card: no React, no DOM.
// Node names must match backend/workflow/builder.py (node_names_for) and GraphAgent.NODE_LABELS.

export const GRAPH_NODE_ORDER = [
  'safety_gate', 'intake', 'ask_parent', 'triage_rules', 'evidence', 'med_safety',
  'decide', 'reasoner', 'critic', 'communicator',
]

export const GRAPH_NODE_ICONS = {
  safety_gate: 'health_and_safety',
  intake: 'psychology_alt',
  ask_parent: 'help',
  triage_rules: 'rule',
  evidence: 'menu_book',
  med_safety: 'medication',
  decide: 'alt_route',
  reasoner: 'psychology',
  critic: 'fact_check',
  communicator: 'edit_note',
}

export const URGENCY_RANK = ['self_care', 'routine', 'soon', 'urgent', 'emergency']

export const isGraphNode = (key) => GRAPH_NODE_ORDER.includes(key)

/** True when the trace comes from the LangGraph pipeline (final trace or live stream). */
export function isGraphTrace(trace) {
  if (!trace) return false
  if (trace.graph) return true
  return GRAPH_NODE_ORDER.some((k) => k in trace)
}

/**
 * Timeline rows, in the order the nodes finished.
 * Final trace: trace.graph.nodes (every node has ms). Live stream: one key per finished node.
 */
export function timelineRows(trace) {
  if (!trace) return []
  if (trace.graph?.nodes) {
    return trace.graph.nodes.map((n) => ({
      node: n.node, ms: n.ms ?? null, kind: n.kind || 'deterministic',
      llmCalls: n.llm_calls || 0, note: n.note || null, urgency: null,
    }))
  }
  return GRAPH_NODE_ORDER.filter((k) => k in trace).map((k) => {
    const d = trace[k] || {}
    return {
      node: k, ms: trace.latencies?.[k] ?? null, kind: d.kind || 'deterministic',
      llmCalls: d.llm_calls || 0, note: d.note || null, urgency: d.urgency || null,
    }
  })
}

/** Bar width (0-100) of each row relative to the slowest node. */
export function barWidths(rows) {
  const max = Math.max(1, ...rows.map((r) => r.ms || 0))
  return rows.map((r) => (r.ms ? Math.max(3, Math.round((r.ms / max) * 100)) : 0))
}

export const stripId = (id) => String(id || '').replace(/^PO:/, '')

/** What the ontology contributed to the answer; null when the trace has no graph block. */
export function chainOf(trace) {
  const g = trace?.graph
  if (!g) return null
  const findings = g.findings || {}
  const rules = g.rules || {}
  const present = Object.keys(findings).filter((k) => findings[k] === 'present')
  const unknown = Object.keys(findings).filter((k) => findings[k] === 'unknown')
  return {
    variant: g.variant,
    totalMs: g.total_ms ?? null,
    llmCalls: g.llm_calls ?? 0,
    present,
    unknownCount: unknown.length,
    emergencySigns: rules.emergency_signs || [],
    rules: rules.fired || [],
    classifications: rules.classifications || [],
    floor: rules.floor_urgency || null,
    urgency: g.final?.urgency || null,
    decidedBy: g.final?.decided_by || null,
    unverified: Boolean(g.final?.unverified),
    reasoner: g.reasoner || null,
    critic: g.critic || null,
    medAlerts: g.med_alerts || [],
    ontologyVersion: rules.ontology_version || null,
  }
}

export const formatMs = (ms) => (ms == null ? '' : ms < 1000 ? `${Math.round(ms)}ms` : `${(ms / 1000).toFixed(1)}s`)

// ---------------------------------------------------------------------------------------------------------------------
// Clarification card

export const ANSWERS = ['yes', 'no', 'unsure']
export const AGE_UNITS = ['day', 'week', 'month', 'year']

/** Question kinds the card can draw. An item without a kind is a yes / no / not sure question. */
export const kindOf = (item) => item.kind || 'yes_no'

/**
 * Every clarification is drawn by the same card. Responses without structured items (the age question of older
 * backends, the legacy and no-ontology pipelines) only carry question texts plus one shared list of quick answers,
 * so they become a single "choice" item.
 */
export function toCardItems(response) {
  if (response.clarification_items?.length > 0) return response.clarification_items
  const question = (response.clarification_questions || []).join(' ')
  if (!question) return []
  return [{ id: 'choice', kind: 'choice', question, options: response.clarification_options || [] }]
}

/** The age as {n, unit}, or null until both a usable number and the unit are given: "3" could be weeks or years. */
export function ageOf(answer) {
  const text = (answer?.value || '').replace(',', '.')
  if (!AGE_UNITS.includes(answer?.unit) || !/^\d{1,3}(\.\d)?$/.test(text)) return null
  const n = Number(text)
  if (n <= 0 || (answer.unit === 'day' && !Number.isInteger(n))) return null
  return { n, unit: answer.unit }
}

// "2.5 years" is written as "30 months": text parsers that look for "<digits> years" would read "5 years".
const SMALLER_UNIT = { year: ['month', 12], month: ['day', 30], week: ['day', 7] }

function ageSentence({ n, unit }, t) {
  if (Number.isInteger(n)) return t(`chat.clarifyAgeReply.${unit}`, { count: n })
  const [smaller, factor] = SMALLER_UNIT[unit]
  return t(`chat.clarifyAgeReply.${smaller}`, { count: Math.round(n * factor) })
}

/** An item the parent did not touch has no value at all, so it can never be mistaken for a "no". */
function valueOf(item, answer) {
  const kind = kindOf(item)
  if (kind === 'age') return ageOf(answer) ?? undefined
  if (kind === 'multi') return answer && (answer.none || answer.ids.length > 0) ? answer.ids : undefined
  if (answer == null) return undefined
  return kind === 'choice' ? item.options.indexOf(answer) : answer
}

/** Tick or untick one option of a "multi" item. "None of these" and the signs exclude each other. */
export function toggleMulti(answer, id) {
  const ids = answer?.ids || []
  return { ids: ids.includes(id) ? ids.filter((x) => x !== id) : [...ids, id], none: false }
}
export const toggleNone = (answer) => ({ ids: [], none: !answer?.none })

/**
 * The same answers in a form the backend reads without a language model: [{item_id, value}].
 * For "multi", an empty list means the parent pressed "none of these".
 */
export function structuredAnswers(items, answers) {
  return items
    .map((item, i) => ({ item_id: item.id, value: valueOf(item, answers[i]) }))
    .filter((a) => a.value !== undefined)
}

/**
 * Turn the card's answers into one natural-language reply that the backend Matcher and the Intake model can read.
 * "unsure" and unticked signs add nothing: an unmentioned finding is already "unknown" for the rule engine.
 * With `short`, the signs denied by "none of these" are listed in one sentence, for the parent's own chat bubble.
 */
export function composeReply(items, answers, freeText, t, { short = false } = {}) {
  const parts = []
  const say = (yes, symptom) => parts.push(t(yes ? 'chat.clarifyYes' : 'chat.clarifyNo', { symptom: symptom.toLowerCase() }))
  items.forEach((item, i) => {
    const a = answers[i]
    const value = valueOf(item, a)
    if (value === undefined) return
    const kind = kindOf(item)
    if (kind === 'age') {
      parts.push(ageSentence(value, t))
      return
    }
    if (kind === 'choice') {
      parts.push(items.length === 1 ? a : `${item.question} ${a}.`)
      return
    }
    if (kind === 'multi') {
      const options = item.options || []
      if (!a.none) options.filter((o) => value.includes(o.id)).forEach((o) => say(true, o.label))
      else if (short) parts.push(t('chat.clarifyNoneOf', { list: options.map((o) => o.label.toLowerCase()).join(', ') }))
      else options.forEach((o) => say(false, o.label))
      return
    }
    if (a !== 'yes' && a !== 'no') return
    const symptom = (item.symptom || '').trim()
    if (symptom) say(a === 'yes', symptom)
    else parts.push(`${item.question} ${(item.options || [])[a === 'yes' ? 0 : 1] || a}.`)
  })
  const extra = (freeText || '').trim()
  if (extra) parts.push(extra)
  if (parts.length === 0) parts.push(t('chat.clarifySkipMessage'))
  return parts.join(items.length === 1 && kindOf(items[0]) === 'choice' ? '. ' : ' ')
}

/** A half-filled age blocks sending, so the number is never dropped without the parent noticing. */
export const isIncomplete = (items, answers) =>
  items.some((item, i) => kindOf(item) === 'age' && Boolean(answers[i]?.value || answers[i]?.unit) && !ageOf(answers[i]))

export const hasAnswer = (items, answers, freeText) =>
  structuredAnswers(items, answers).length > 0 || Boolean((freeText || '').trim())
