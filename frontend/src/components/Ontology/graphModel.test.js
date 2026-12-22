import { describe, it, expect } from 'vitest'
import { readFileSync } from 'node:fs'
import {
  LEGEND_TYPES, View, buildIndex, fitTransform, focusTransform, groupsOf, labelOf, levelIdOf, search,
} from './graphModel'
import en from '../../i18n/locales/en.json'
import vi from '../../i18n/locales/vi.json'

const data = JSON.parse(readFileSync('public/ontology/pedonto.graph.json', 'utf-8'))
const index = buildIndex(data)

describe('graph model', () => {
  it('lists every link on both of its ends', () => {
    const total = [...index.adj.values()].reduce((n, l) => n + l.length, 0)
    expect(total).toBe(data.links.length * 2)
  })

  it('starts with the five urgency levels', () => {
    const v = new View(index)
    expect([...v.vis.keys()].sort()).toEqual(data.nodes.filter((n) => n.type === 'UrgencyLevel').map((n) => n.id).sort())
    expect(v.vis.size).toBe(5)
  })

  it('expands in steps of 14 and reports what is left', () => {
    const v = new View(index)
    // the best connected node, so that one step of 14 is not enough
    const id = [...index.nodes.keys()].sort((a, b) => v.neighbours(b).length - v.neighbours(a).length)[0]
    const total = v.neighbours(id).length
    expect(total).toBeGreaterThan(14)
    const own = v.vis.has(id) ? 0 : 1                  // expanding a node that is not on screen adds it too
    const before = v.vis.size
    const left = v.expand(id)
    expect(v.vis.size).toBe(before + own + 14)
    expect(left).toBe(total - 14)
    expect(v.hiddenCount(id)).toBe(left)
    while (v.hiddenCount(id) > 0) v.expand(id)
    expect(v.hiddenCount(id)).toBe(0)
    for (const e of v.neighbours(id)) expect(v.vis.has(e.to)).toBe(true)
  })

  it('never shows a node twice and keeps new nodes near their parent', () => {
    const v = new View(index)
    v.expand('PO:urg_emergency')
    const parent = v.vis.get('PO:urg_emergency')
    for (const e of v.neighbours('PO:urg_emergency').slice(0, 14)) {
      const c = v.vis.get(e.to)
      expect(Math.hypot(c.x - parent.x, c.y - parent.y)).toBeLessThan(60)
    }
  })

  it('hides a type from expansion and edges when its legend entry is off', () => {
    const v = new View(index)
    v.toggleType('EvidenceSource')
    v.expand('PO:urg_emergency')
    v.expand('PO:rule_c_b10_fever_with_stiff_neck')
    expect([...v.vis.keys()].some((id) => index.nodes.get(id).type === 'EvidenceSource')).toBe(false)
    expect(v.edges().every((l) => v.shown(l.source) && v.shown(l.target))).toBe(true)
    v.toggleType('EvidenceSource')
    expect(v.hidden.size).toBe(0)
  })

  it('settles: the layout stops moving and stays finite', () => {
    const v = new View(index)
    v.expand('PO:urg_emergency'); v.expand('PO:rule_c_b10_fever_with_stiff_neck')
    let steps = 0
    while (v.tick() && steps < 3000) steps++
    expect(steps).toBeLessThan(3000)
    for (const p of v.vis.values()) { expect(Number.isFinite(p.x) && Number.isFinite(p.y)).toBe(true) }
  })

  it('fits the visible nodes inside the canvas', () => {
    const v = new View(index)
    v.expand('PO:urg_emergency')
    for (let i = 0; i < 300; i++) v.tick()
    const tf = fitTransform(v, 800, 600)
    for (const p of v.vis.values()) {
      const x = p.x * tf.k + tf.x, y = p.y * tf.k + tf.y
      expect(x).toBeGreaterThan(0); expect(x).toBeLessThan(800)
      expect(y).toBeGreaterThan(60); expect(y).toBeLessThan(600 - 70)
    }
  })

  it('finds concepts in both languages and by id', () => {
    expect(search(index, 'sốt').some((n) => n.id === 'PO:fd_fever')).toBe(true)
    expect(search(index, 'fever').some((n) => n.id === 'PO:fd_fever')).toBe(true)
    expect(search(index, 'po:ds_stiff')[0].id).toBe('PO:ds_stiff_neck')
    expect(search(index, '   ')).toEqual([])
    expect(search(index, 'fever', 3).length).toBeLessThanOrEqual(3)
  })

  it('ignores accents when none were typed, and respects them when they were', () => {
    expect(search(index, 'sot')[0].id).toBe('PO:fd_fever')
    expect(search(index, 'tieu chay').some((n) => n.id === 'PO:fd_diarrhoea')).toBe(true)
    expect(search(index, 'sốt').every((n) => n.label_vi.toLowerCase().includes('sốt'))).toBe(true)
  })

  it('puts the chosen node in the middle of the free area', () => {
    const v = new View(index)
    v.add('PO:fd_fever'); v.expand('PO:fd_fever')
    for (let i = 0; i < 300; i++) v.tick()
    const tf = focusTransform(v, 'PO:fd_fever', 800, 600, { top: 70, bottom: 90 }), p = v.vis.get('PO:fd_fever')
    expect(p.x * tf.k + tf.x).toBeCloseTo(400)
    expect(p.y * tf.k + tf.y).toBeCloseTo(70 + (600 - 160) / 2)
  })

  it('falls back across languages for a label', () => {
    expect(labelOf({ id: 'PO:x', label_en: 'a' }, 'vi')).toBe('a')
    expect(labelOf({ id: 'PO:x' }, 'en')).toBe('x')
  })

  it('has a colour for every type in the legend', () => {
    for (const t of LEGEND_TYPES) expect(data.nodes.some((n) => n.type === t)).toBe(true)
  })
})

describe('side panel groups', () => {
  it('show every connection once, apart from colours and the link to a care level', () => {
    for (const [id, adj] of index.adj) {
      if (index.nodes.get(id).type === 'ColorMapping') continue
      const expected = new Set(adj
        .filter((e) => index.nodes.get(e.to).type !== 'ColorMapping' && !(e.rel === 'hasUrgency' && e.out))
        .map((e) => `${e.to} ${e.rel} ${e.out}`))
      const rows = groupsOf(index, id).flatMap((g) => g.rows.map((r) => `${r.to} ${r.rel} ${g.out}`))
      expect(rows.length, id).toBe(new Set(rows).size)
      expect(new Set(rows), id).toEqual(expected)
    }
  })

  it('put what a rule concludes first, then what it needs, and its source last', () => {
    const keys = groupsOf(index, 'PO:rule_c_b10_fever_with_danger_sign').map((g) => g.key)
    expect(keys.slice(0, 2)).toEqual(['concludes.out', 'requires.out'])
    expect(keys.at(-1)).toBe('supportedBy.out')
  })

  it('know the care level of every rule and classification', () => {
    expect(levelIdOf(index, 'PO:rule_c_b10_fever_with_danger_sign')).toBe('PO:urg_emergency')
    expect(levelIdOf(index, 'PO:fd_fever')).toBeNull()
    for (const n of index.nodes.values()) {
      if (n.type === 'TriageRule' || n.type === 'Classification') expect(levelIdOf(index, n.id), n.id).toMatch(/^PO:urg_/)
    }
  })

  it('have a title for every kind of connection in the data, in both languages', () => {
    const keys = new Set([...index.nodes.keys()].flatMap((id) => groupsOf(index, id).map((g) => g.key)))
    for (const dict of [en, vi]) {
      for (const key of keys) { const [rel, side] = key.split('.'); expect(dict.ontology.group[rel]?.[side], key).toBeTruthy() }
      for (const n of index.nodes.values()) {
        if (n.type === 'EvidenceSource') expect(dict.ontology.source[n.id.replace('PO:', '')], n.id).toBeTruthy()
      }
    }
  })
})
