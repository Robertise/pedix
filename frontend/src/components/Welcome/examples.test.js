import { describe, it, expect } from 'vitest'
import { readFileSync } from 'node:fs'
import en from '../../i18n/locales/en.json'
import vi from '../../i18n/locales/vi.json'
import { buildIndex, levelIdOf } from '../Ontology/graphModel'
import { sampleTrace } from './traceSample'

const index = buildIndex(JSON.parse(readFileSync('public/ontology/pedonto.graph.json', 'utf-8')))

describe('the examples on the welcome page', () => {
  it('the hero shows the level the ontology gives that case, in the words of its rule', () => {
    const rule = index.nodes.get('PO:rule_pedix_d2c_fever_under_3_months')
    expect(levelIdOf(index, rule.id)).toBe('PO:urg_urgent')
    expect(en.welcome.example.why).toBe(rule.label_en)
    expect(vi.welcome.example.why).toBe(rule.label_vi)
  })

  it('the hero does not mention a sign that would make the case an emergency', () => {
    expect(levelIdOf(index, 'PO:rule_pedix_d2c_fever_with_danger')).toBe('PO:urg_emergency')
    expect(en.welcome.example.query).not.toMatch(/feed|flopp/i)
    expect(vi.welcome.example.query).not.toMatch(/bú|mềm/i)
  })

  it('the recorded run only names concepts of the ontology and ends on the level of its rule', () => {
    const { graph } = sampleTrace()
    for (const id of [...Object.keys(graph.findings), ...graph.rules.fired, ...graph.rules.classifications]) expect(index.nodes.has(id), id).toBe(true)
    expect(levelIdOf(index, graph.rules.fired[0])).toBe(`PO:urg_${graph.final.urgency}`)
  })
})
