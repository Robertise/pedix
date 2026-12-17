// Pure logic of the ontology explorer: no React and no DOM, so it can be tested on its own.
// Data comes from ontology/dist/pedonto.graph.json (nodes with `type`, `label_en`, `label_vi`; links with `rel`).

export const TYPE_COLOR = {
  Finding: '#2a9bb0', DangerSign: '#d94b4b', TriageRule: '#8a63d2', Classification: '#e08a2e',
  AssessmentGroup: '#c9a227', UrgencyLevel: '#3b7dd8', AgeGroup: '#7a8794', Medication: '#3f9d6b',
  Action: '#b8639d', CareSetting: '#b8639d', EvidenceSource: '#8d7b68', ColorMapping: '#999999',
}
/** Types shown in the legend (ColorMapping is plumbing, not content). */
export const LEGEND_TYPES = Object.keys(TYPE_COLOR).filter((t) => t !== 'ColorMapping')
const RADIUS = { UrgencyLevel: 15, AssessmentGroup: 12, Classification: 9, DangerSign: 9, TriageRule: 6, EvidenceSource: 7, AgeGroup: 7 }
export const radiusOf = (type) => RADIUS[type] || 7

export const EXPAND_STEP = 14

export function labelOf(node, lang) {
  const own = lang === 'vi' ? node.label_vi : node.label_en
  return own || node.label_en || node.label_vi || node.id.replace('PO:', '')
}

/** Adjacency of the whole graph: every link is listed on both ends (`out` says which end it leaves). */
export function buildIndex(data) {
  const nodes = new Map(data.nodes.map((n) => [n.id, n]))
  const adj = new Map(data.nodes.map((n) => [n.id, []]))
  for (const l of data.links) {
    if (!nodes.has(l.source) || !nodes.has(l.target)) continue
    adj.get(l.source).push({ to: l.target, rel: l.rel, out: true, page: l.page, n: l.n })
    adj.get(l.target).push({ to: l.source, rel: l.rel, out: false, page: l.page, n: l.n })
  }
  return { nodes, adj, links: data.links }
}

/** Nodes matching a search text in either language or by id; at most `limit`, exact-prefix matches first. */
export function search(index, text, limit = 12) {
  const q = text.trim().toLowerCase()
  if (!q) return []
  const hits = []
  for (const n of index.nodes.values()) {
    if (n.type === 'ColorMapping') continue
    const hay = [n.label_en, n.label_vi, n.id].map((s) => (s || '').toLowerCase())
    const at = Math.min(...hay.map((h) => { const i = h.indexOf(q); return i < 0 ? 1e9 : i }))
    if (at < 1e9) hits.push([at, n])
  }
  hits.sort((a, b) => a[0] - b[0] || a[1].id.localeCompare(b[1].id))
  return hits.slice(0, limit).map((h) => h[1])
}

/** What is on screen and what is still hidden behind each node. */
export class View {
  constructor(index) {
    this.index = index
    this.hidden = new Set()          // node types switched off in the legend
    this.reset()
  }

  reset() {
    this.vis = new Map()             // id -> {id, x, y, vx, vy, fixed}
    this.given = new Map()           // id -> how many distinct neighbours were already offered
    for (const n of this.index.nodes.values()) if (n.type === 'UrgencyLevel') this.add(n.id)
    this.heat = 1
  }

  add(id, near) {
    if (this.vis.has(id)) return this.vis.get(id)
    const base = near ? this.vis.get(near) : null
    const jitter = () => (Math.random() - 0.5) * 40
    const v = { id, x: base ? base.x + jitter() : (Math.random() - 0.5) * 200, y: base ? base.y + jitter() : (Math.random() - 0.5) * 200, vx: 0, vy: 0, fixed: false }
    this.vis.set(id, v)
    return v
  }

  shown(id) { return !this.hidden.has(this.index.nodes.get(id).type) }

  /** Distinct neighbours of `id` that pass the legend filter, in data order. */
  neighbours(id) {
    const seen = new Set()
    return this.index.adj.get(id).filter((e) => this.shown(e.to) && !seen.has(e.to) && seen.add(e.to))
  }

  /** Reveal up to `step` more neighbours of `id`; returns how many are still hidden afterwards. */
  expand(id, step = EXPAND_STEP) {
    this.add(id)
    const list = this.neighbours(id)
    let i = this.given.get(id) || 0
    let added = 0
    for (; i < list.length && added < step; i++) {
      if (!this.vis.has(list[i].to)) { this.add(list[i].to, id); added++ }
    }
    this.given.set(id, i)
    this.heat = 1
    return list.slice(i).filter((e) => !this.vis.has(e.to)).length
  }

  /** How many neighbours of `id` are not on screen yet. */
  hiddenCount(id) { return this.neighbours(id).filter((e) => !this.vis.has(e.to)).length }

  edges() {
    return this.index.links.filter((l) => this.vis.has(l.source) && this.vis.has(l.target) && this.shown(l.source) && this.shown(l.target))
  }

  toggleType(type) {
    if (this.hidden.has(type)) this.hidden.delete(type); else this.hidden.add(type)
    this.heat = 1
  }

  /** One step of the force layout. Returns true while the picture is still moving. */
  tick(edges = this.edges()) {
    const ns = [...this.vis.values()].filter((v) => this.shown(v.id))
    for (let i = 0; i < ns.length; i++) {
      const p = ns[i]
      for (let j = i + 1; j < ns.length; j++) {
        const q = ns[j]
        let dx = p.x - q.x, dy = p.y - q.y
        const d = Math.max(dx * dx + dy * dy, 400)
        if (d > 640000) continue
        const f = 9000 / d, s = Math.sqrt(d)
        dx /= s; dy /= s
        p.vx += dx * f; p.vy += dy * f; q.vx -= dx * f; q.vy -= dy * f
      }
      p.vx -= p.x * 0.0015; p.vy -= p.y * 0.0015
    }
    for (const l of edges) {
      const p = this.vis.get(l.source), q = this.vis.get(l.target)
      let dx = q.x - p.x, dy = q.y - p.y
      const d = Math.hypot(dx, dy) || 1
      const f = (d - 120) * 0.03
      dx /= d; dy /= d
      p.vx += dx * f; p.vy += dy * f; q.vx -= dx * f; q.vy -= dy * f
    }
    let energy = 0
    for (const p of ns) {
      if (p.fixed) { p.vx = p.vy = 0; continue }
      p.vx = Math.max(-12, Math.min(12, p.vx * 0.82))
      p.vy = Math.max(-12, Math.min(12, p.vy * 0.82))
      p.x += p.vx; p.y += p.vy
      energy += p.vx * p.vx + p.vy * p.vy
    }
    const calm = ns.length === 0 || energy / ns.length < 0.02
    this.heat = calm ? this.heat * 0.9 : 1
    return this.heat > 0.05
  }
}

/**
 * Bounding box of the visible nodes as a view transform {k, x, y} that fits a W x H canvas.
 * `top` and `bottom` keep the nodes clear of the search bar and the legend that float over the canvas.
 */
export function fitTransform(view, W, H, { top = 60, bottom = 70 } = {}) {
  const vs = [...view.vis.values()].filter((v) => view.shown(v.id))
  const usable = Math.max(100, H - top - bottom)
  if (!vs.length) return { k: 1, x: W / 2, y: top + usable / 2 }
  const xs = vs.map((v) => v.x), ys = vs.map((v) => v.y)
  const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys)
  const k = Math.min(2, 0.9 * Math.min(W / (x1 - x0 + 80), usable / (y1 - y0 + 80)))
  return { k, x: W / 2 - ((x0 + x1) / 2) * k, y: top + usable / 2 - ((y0 + y1) / 2) * k }
}
