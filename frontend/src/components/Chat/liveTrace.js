// The live reasoning trace as plain data: no React, no DOM. ChatWindow feeds it the server's events, the panel draws it.
//
//   { startedAt, endedAt, running: [node], rows: [{ id, node, ms, kind, llmCalls, note, urgency, detail, at, delay }] }
//
// A row exists only once its agent has FINISHED: the panel starts empty and grows, it never shows greyed-out steps.
// Rows are kept in the order they finished, so an agent that runs twice (intake after a reply) gets two rows.

/** Agents that finish together still rise one after the other. This only delays the animation; `ms` is the real time. */
export const STAGGER_MS = 140

export const startLive = (now) => ({ startedAt: now, endedAt: null, running: [], rows: [], revealAt: 0 })

/** Reducer: previous live trace + one `stage_update` event -> next live trace. */
export function applyStage(live, event, now) {
  const { stage, status, data } = event
  if (!stage) return live
  const running = live.running.filter((n) => n !== stage)
  if (status === 'running') return { ...live, running: [...running, stage] }
  if (status !== 'done') return { ...live, running }

  const revealAt = Math.max(now, live.revealAt + STAGGER_MS)
  const row = {
    id: live.rows.length, node: stage, ms: event.latency_ms ?? null, kind: data?.kind || 'deterministic',
    llmCalls: data?.llm_calls || 0, note: data?.note || null, urgency: data?.urgency || null, detail: data?.detail || null,
    at: now, delay: revealAt - now,
  }
  return { ...live, running, revealAt, rows: [...live.rows, row] }
}

/** The answer (or an error) arrived: nothing runs any more, and the conclusion rises after the last row. */
export const endLive = (live, now) => ({
  ...live, running: [], endedAt: now, endDelay: Math.max(0, live.revealAt + STAGGER_MS - now),
})

/** The step to name in the "working on" line: the one that started last. */
export const currentStage = (live) => live?.running?.at(-1) || null

/** Time and model calls of this turn. Waiting for the parent's reply is not counted; parallel agents count once. */
export function turnTotals(trace) {
  const live = trace?.live
  if (live?.endedAt) {
    return { ms: live.endedAt - live.startedAt, calls: live.rows.reduce((n, r) => n + r.llmCalls, 0) }
  }
  return { ms: trace?.graph?.total_ms ?? null, calls: trace?.graph?.llm_calls ?? 0 }
}

const MONTH = 30
const MAX_DENIED = 3

function ageText(days, t) {
  if (days == null) return t('age.unknown')
  if (days < 2 * MONTH) return t('age.days', { count: days })
  if (days < 2 * 365) return t('age.months', { count: Math.floor(days / MONTH) })
  return t('age.yearsOnly', { count: Math.floor(days / 365) })
}

/** One line saying what the agent found, or null when the row has no structured result (older traces). */
export function resultText(row, t, nameOf) {
  const d = row.detail
  // the parent's reply restarts the paused run: the row that asked reports the reply, without further data
  if (row.node === 'ask_parent' && row.at && !d) return t('trace.result.ask_parent.received')
  if (!d) return null
  const r = (key, vars) => t(`trace.result.${row.node}.${key}`, vars)
  const level = (id) => t(`urgency.${id}`, { defaultValue: id })
  const list = (ids) => ids.map(nameOf).join(', ')
  // A round of "none of these" denies a dozen signs at once: name the first few and count the rest.
  const shortList = (ids) => (ids.length <= MAX_DENIED + 1
    ? list(ids)
    : r('absentMore', { list: list(ids.slice(0, MAX_DENIED)), count: ids.length - MAX_DENIED }))
  const join = (...parts) => parts.filter(Boolean).join('. ')

  switch (row.node) {
    case 'safety_gate':
      return r(d.red_flag ? 'redFlag' : 'clear')
    case 'intake':
      return join(ageText(d.age_days, t),
        d.present?.length ? r('present', { list: list(d.present) }) : r('none'),
        d.absent?.length ? r('absent', { list: shortList(d.absent) }) : null)
    case 'interview':
      return d.stop ? r(`stop.${d.stop}`, { defaultValue: r('stop.enough') }) : r('asking', { count: d.questions })
    case 'ask_parent':
      return d.questions ? r('waiting', { count: d.questions }) : null
    case 'triage_rules':
      return join(d.fired ? r('fired', { count: d.fired }) : r('none'), d.floor && r('floor', { level: level(d.floor) }))
    case 'evidence':
      return d.passages ? r('found', { count: d.passages, sources: d.sources.join(', ') }) : r('none')
    case 'med_safety':
      return d.cautions ? r('cautions', { count: d.cautions }) : r('none')
    case 'decide':
      return d.conclusive ? join(r('conclusive'), row.urgency && r('level', { level: level(row.urgency) })) : r('open')
    case 'reasoner':
      return d.failed ? r('failed') : r('proposed', { confidence: r(`confidence.${d.confidence}`, { defaultValue: d.confidence }) })
    case 'critic':
      return join(r(`verdict.${d.verdict}`, { defaultValue: d.verdict }), row.urgency && r('level', { level: level(row.urgency) }))
    case 'communicator':
      return r(d.delegated ? 'delegated' : 'written')
    default:
      return null
  }
}
