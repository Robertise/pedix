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

/**
 * Turn the card's answers into one natural-language reply that the backend Matcher and the Intake model can read.
 * "unsure" adds nothing: an unmentioned finding is already "unknown" for the rule engine.
 */
export function composeReply(items, answers, freeText, t) {
  const parts = []
  items.forEach((item, i) => {
    const a = answers[i]
    if (a !== 'yes' && a !== 'no') return
    const symptom = (item.symptom || '').trim()
    if (symptom) {
      parts.push(t(a === 'yes' ? 'chat.clarifyYes' : 'chat.clarifyNo', { symptom: symptom.toLowerCase() }))
    } else {
      parts.push(`${item.question} ${(item.options || [])[a === 'yes' ? 0 : 1] || a}.`)
    }
  })
  const extra = (freeText || '').trim()
  if (extra) parts.push(extra)
  if (parts.length === 0) parts.push(t('chat.clarifySkipMessage'))
  return parts.join(' ')
}

export const hasAnswer = (answers, freeText) =>
  answers.some((a) => a === 'yes' || a === 'no' || a === 'unsure') || Boolean((freeText || '').trim())
