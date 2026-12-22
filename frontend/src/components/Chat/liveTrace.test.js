import { describe, it, expect } from 'vitest'
import i18n, { setLang } from '../../i18n'
import en from '../../i18n/locales/en.json'
import vi from '../../i18n/locales/vi.json'
import { STAGGER_MS, applyStage, currentStage, endLive, resultText, startLive, turnTotals } from './liveTrace'

const running = (stage) => ({ stage, status: 'running' })
const done = (stage, data = {}, latency_ms = 5) => ({ stage, status: 'done', data, latency_ms })
const play = (events, now = 1000) => events.reduce((live, e) => applyStage(live, e, now), startLive(now))

describe('live trace', () => {
  it('starts empty and adds a row only when an agent is done', () => {
    let live = startLive(1000)
    expect(live.rows).toEqual([])
    live = applyStage(live, running('intake'), 1001)
    expect(live.rows).toEqual([])
    expect(currentStage(live)).toBe('intake')
    live = applyStage(live, done('intake', { kind: 'llm', llm_calls: 1, detail: { age_days: 1200 } }, 850), 1851)
    expect(live.rows).toHaveLength(1)
    expect(live.rows[0]).toMatchObject({ node: 'intake', ms: 850, kind: 'llm', llmCalls: 1, detail: { age_days: 1200 } })
    expect(currentStage(live)).toBeNull()
  })

  it('keeps finishing order for parallel agents and repeats an agent that runs twice', () => {
    const live = play([running('triage_rules'), running('evidence'), done('triage_rules'), done('evidence'),
      done('ask_parent'), done('triage_rules')])
    expect(live.rows.map((r) => r.node)).toEqual(['triage_rules', 'evidence', 'ask_parent', 'triage_rules'])
    expect(new Set(live.rows.map((r) => r.id)).size).toBe(4)
  })

  it('names another running agent when a parallel one ends', () => {
    expect(currentStage(play([running('evidence'), running('triage_rules'), done('triage_rules')]))).toBe('evidence')
  })

  it('staggers the animation of agents that finish together, without touching their real time', () => {
    const live = play([done('triage_rules', {}, 3), done('med_safety', {}, 1), done('decide', {}, 0)])
    expect(live.rows.map((r) => r.delay)).toEqual([0, STAGGER_MS, 2 * STAGGER_MS])
    expect(live.rows.map((r) => r.ms)).toEqual([3, 1, 0])
    expect(applyStage(live, done('reasoner'), 9000).rows[3].delay).toBe(0)
    expect(endLive(live, 1000).endDelay).toBe(3 * STAGGER_MS)
  })

  it('counts this turn only: wall-clock time and model calls', () => {
    const live = endLive(play([done('intake', { llm_calls: 1 }), done('reasoner', { llm_calls: 1 })], 1000), 9000)
    const graph = { total_ms: 99999, llm_calls: 5 }
    expect(turnTotals({ live, graph })).toEqual({ ms: 8000, calls: 2 })
    expect(turnTotals({ graph })).toEqual({ ms: 99999, calls: 5 })
  })
})

describe('result lines', () => {
  const nameOf = (id) => ({ a: 'sốt', b: 'ho', c: 'khó thở' })[id]
  const line = (node, detail, extra) => resultText({ node, detail, at: 1, ...extra }, i18n.t.bind(i18n), nameOf)

  it('reads naturally in Vietnamese', () => {
    setLang('vi')
    expect(line('intake', { age_days: 1460, present: ['a', 'b'], absent: ['c'] })).toBe('4 tuổi. Có: sốt, ho. Không: khó thở')
    expect(line('triage_rules', { fired: 1, floor: 'soon', classifications: [] })).toBe('1 luật kích hoạt. Mức tối thiểu: Sớm đi khám')
    expect(line('evidence', { passages: 5, sources: ['CDC', 'WHO'] })).toBe('5 đoạn hướng dẫn, nguồn: CDC, WHO')
    expect(line('critic', { verdict: 'raise' }, { urgency: 'urgent' })).toBe('Nâng mức khẩn cấp. Mức: Cần gấp')
    expect(line('ask_parent', { questions: 3 })).toBe('Đang chờ bạn trả lời 3 câu hỏi')
    expect(line('ask_parent', null)).toBe('Đã nhận câu trả lời của bạn')
    expect(line('interview', { questions: 2, stop: null })).toBe('Cần hỏi thêm 2 câu')
    expect(line('interview', { questions: 0, stop: 'enough' })).toBe('Đã đủ dữ kiện, không cần hỏi thêm')
  })

  it('handles babies, unknown ages and empty results in English', () => {
    setLang('en')
    expect(line('intake', { age_days: 21, present: [], absent: [] })).toBe('21 days old. No findings recognised yet')
    expect(line('intake', { age_days: 300, present: [] })).toContain('10 months old')
    expect(line('intake', { age_days: null, present: ['b'] })).toBe('Unknown age. Has: ho')
    expect(line('triage_rules', { fired: 0, floor: null })).toBe('No rule fired')
    expect(line('evidence', { passages: 0, sources: [] })).toBe('No matching guideline passage')
  })

  it('returns nothing for rows without a result, so the general description is shown', () => {
    expect(line('evidence', null)).toBeNull()
    expect(line('some_new_node', { x: 1 })).toBeNull()
  })

  it('has the same texts in both languages', () => {
    const keys = (o, p = '') => Object.entries(o).flatMap(([k, v]) => (typeof v === 'object' ? keys(v, `${p}${k}.`) : [`${p}${k}`]))
    const plain = (o) => [...new Set(keys(o).map((k) => k.replace(/_(one|other)$/, '')))].sort()
    expect(plain(vi.trace.result)).toEqual(plain(en.trace.result))
  })
})
