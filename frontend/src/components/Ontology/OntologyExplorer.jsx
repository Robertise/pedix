/* eslint-disable react-hooks/immutability -- the force layout is mutable simulation state that handlers and the animation
   loop change on purpose; React only re-renders the side panel (through `bump`). */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useThemeStore } from '../../store/themeStore'
import {
  LEGEND_TYPES, TYPE_COLOR, View, buildIndex, fitTransform, labelOf, radiusOf, search,
} from './graphModel'

/** Canvas cannot read CSS classes, so the few neutral colours it needs are read from the design tokens. */
function readPalette() {
  const css = getComputedStyle(document.documentElement)
  const get = (name, fallback) => css.getPropertyValue(name).trim() || fallback
  return {
    ink: get('--color-on-surface', '#1d2330'),
    edge: get('--color-outline-variant', '#c9cfdb'),
    edgeHot: get('--color-outline', '#6b7385'),
    ring: get('--color-primary', '#2f66c8'),
    panel: get('--color-surface-container-lowest', '#ffffff'),
  }
}

const DATA_URL = `${import.meta.env.BASE_URL}ontology/pedonto.graph.json`

/**
 * Touchable knowledge graph of PedOnto. Click a node to reveal what is connected to it (14 at a time);
 * the side panel lists every connection of the selected node with its source page, and each entry is a button.
 * `focus` is an optional node id to select on load (for links such as /ontology?focus=PO:fd_fever).
 */
export default function OntologyExplorer({ focus }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language === 'vi' ? 'vi' : 'en'
  const { theme } = useThemeStore()
  const [index, setIndex] = useState(null)
  const [error, setError] = useState(false)
  const [picked, setPicked] = useState(undefined)     // undefined: nothing clicked yet, show the `focus` node if any
  const [query, setQuery] = useState('')
  const [, bump] = useState(0)                      // re-render after the view object changes
  const canvasRef = useRef(null)
  // The view is created once per data load; its mutable layout state is changed by handlers and the animation loop.
  const view = useMemo(() => {
    if (!index) return null
    const v = new View(index)
    if (focus && index.nodes.has(focus)) { v.add(focus); v.expand(focus) }
    return v
  }, [index, focus])
  const selected = picked === undefined ? (focus && index?.nodes.has(focus) ? focus : null) : picked
  const setSelected = setPicked
  const stateRef = useRef({ tf: { k: 0.9, x: 0, y: 0 }, size: { W: 800, H: 600 }, fit: true })
  const liveRef = useRef({ selected: null, lang, theme })
  useEffect(() => { liveRef.current = { selected, lang, theme } })

  useEffect(() => {
    let alive = true
    fetch(DATA_URL).then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
      .then((data) => { if (alive) setIndex(buildIndex(data)) })
      .catch(() => { if (alive) setError(true) })
    return () => { alive = false }
  }, [])

  const choose = useCallback((id, { expand = true } = {}) => {
    const s = stateRef.current
    if (!view || !view.index.nodes.has(id)) return
    if (!view.vis.has(id)) {
      const from = liveRef.current.selected
      view.add(id, from && view.vis.has(from) ? from : undefined)
    }
    if (expand) { view.expand(id); s.fit = true }
    view.heat = 1
    setSelected(id)
    bump((n) => n + 1)
  }, [view, setSelected])

  const restart = useCallback(() => {
    if (!view) return
    view.reset(); stateRef.current.fit = true
    setSelected(null)
    bump((n) => n + 1)
  }, [view, setSelected])

  const fitNow = useCallback(() => {
    const s = stateRef.current
    if (view) s.tf = fitTransform(view, s.size.W, s.size.H)
  }, [view])

  // start the simulation once the data is here
  useEffect(() => {
    if (!view) return undefined
    const s = stateRef.current
    s.fit = true
    const cv = canvasRef.current
    if (!cv) return undefined
    const ctx = cv.getContext('2d')
    if (!ctx) return undefined
    let raf = 0
    const resize = () => {
      const dpr = window.devicePixelRatio || 1
      s.size = { W: cv.clientWidth, H: cv.clientHeight }
      cv.width = s.size.W * dpr; cv.height = s.size.H * dpr
      s.dpr = dpr
      if (s.first !== true) { s.first = true; s.tf = { k: 0.9, x: s.size.W / 2, y: s.size.H / 2 } }
    }
    resize()
    const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(resize) : null
    ro?.observe(cv)

    const draw = () => {
      const { tf, size: { W, H } } = s
      const { selected: sel, lang: lg, theme: th } = liveRef.current
      if (s.paletteTheme !== th) { s.palette = readPalette(); s.paletteTheme = th }
      const { ink, edge, edgeHot, ring, panel } = s.palette
      ctx.setTransform(s.dpr || 1, 0, 0, s.dpr || 1, 0, 0)
      ctx.clearRect(0, 0, W, H)
      const sx = (x) => x * tf.k + tf.x, sy = (y) => y * tf.k + tf.y
      const near = new Set()
      if (sel) for (const e of view.index.adj.get(sel)) near.add(e.to)
      const edges = view.edges()
      for (const l of edges) {
        const p = view.vis.get(l.source), q = view.vis.get(l.target)
        const hot = sel && (l.source === sel || l.target === sel)
        const over = s.hoverEdge === l
        ctx.strokeStyle = hot || over ? edgeHot : edge
        ctx.lineWidth = hot || over ? 1.6 : 1
        ctx.beginPath(); ctx.moveTo(sx(p.x), sy(p.y)); ctx.lineTo(sx(q.x), sy(q.y)); ctx.stroke()
      }
      // A relation name is drawn only for the edge under the pointer: labels on every edge overlapped each other.
      if (s.hoverEdge && view.vis.has(s.hoverEdge.source) && view.vis.has(s.hoverEdge.target)) {
        const l = s.hoverEdge, p = view.vis.get(l.source), q = view.vis.get(l.target)
        const label = t(`ontology.rel.${l.rel}`, l.rel)
        ctx.font = '500 12px "Be Vietnam Pro", system-ui'; ctx.textAlign = 'center'
        const mx = (sx(p.x) + sx(q.x)) / 2, my = (sy(p.y) + sy(q.y)) / 2, w = ctx.measureText(label).width + 12
        ctx.fillStyle = panel; ctx.beginPath(); ctx.roundRect(mx - w / 2, my - 11, w, 22, 6); ctx.fill()
        ctx.strokeStyle = edge; ctx.lineWidth = 1; ctx.stroke()
        ctx.fillStyle = ink; ctx.fillText(label, mx, my + 4)
      }
      for (const v of view.vis.values()) {
        const n = view.index.nodes.get(v.id)
        if (!view.shown(v.id)) continue
        const r = radiusOf(n.type) * Math.sqrt(tf.k) + 1, x = sx(v.x), y = sy(v.y)
        const dim = sel && v.id !== sel && !near.has(v.id)
        ctx.globalAlpha = dim ? 0.35 : 1
        ctx.fillStyle = TYPE_COLOR[n.type] || '#888'
        ctx.beginPath(); ctx.arc(x, y, r, 0, 7); ctx.fill()
        if (v.id === sel) { ctx.lineWidth = 3; ctx.strokeStyle = ring; ctx.stroke() }
        if (view.hiddenCount(v.id) > 0) {
          ctx.strokeStyle = TYPE_COLOR[n.type] || '#888'; ctx.lineWidth = 1.5
          ctx.beginPath(); ctx.arc(x, y, r + 3, 0, 7); ctx.stroke()
        }
        if (v.id === sel || v.id === s.hoverNode || (near.has(v.id) && near.size <= 8) || (view.vis.size <= 12 && tf.k > 0.55) || radiusOf(n.type) >= 12) {
          ctx.fillStyle = ink
          ctx.font = `${radiusOf(n.type) >= 12 ? '600 13px' : '400 12px'} "Be Vietnam Pro", system-ui`; ctx.textAlign = 'center'
          const text = labelOf(n, lg)
          ctx.fillText(text.length > 28 ? `${text.slice(0, 27)}…` : text, x, y + r + 13)
        }
        ctx.globalAlpha = 1
      }
    }

    const loop = () => {
      const moving = view.tick()
      if (!moving && s.fit) { s.fit = false; s.tf = fitTransform(view, s.size.W, s.size.H) }
      draw()
      raf = requestAnimationFrame(loop)
    }
    raf = requestAnimationFrame(loop)

    // pointer: drag a node, drag the background, click to choose
    const pick = (mx, my) => {
      let best = null, bd = 1e9
      for (const v of view.vis.values()) {
        if (!view.shown(v.id)) continue
        const n = view.index.nodes.get(v.id)
        const d = Math.hypot(v.x * s.tf.k + s.tf.x - mx, v.y * s.tf.k + s.tf.y - my)
        if (d < radiusOf(n.type) * Math.sqrt(s.tf.k) + 8 && d < bd) { best = v; bd = d }
      }
      return best
    }
    let drag = null, pan = null, moved = false
    const pos = (e) => { const r = cv.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top] }
    const down = (e) => {
      const [mx, my] = pos(e); moved = false
      cv.setPointerCapture?.(e.pointerId)
      const v = pick(mx, my)
      if (v) { drag = v; v.fixed = true } else pan = { x: mx, y: my, vx: s.tf.x, vy: s.tf.y }
    }
    const move = (e) => {
      const [mx, my] = pos(e)
      if (drag) { moved = true; drag.x = (mx - s.tf.x) / s.tf.k; drag.y = (my - s.tf.y) / s.tf.k; view.heat = Math.max(view.heat, 0.3) }
      else if (pan) { moved = true; s.tf = { ...s.tf, x: pan.vx + mx - pan.x, y: pan.vy + my - pan.y } }
      else {
        const over = pick(mx, my)
        cv.style.cursor = over ? 'pointer' : 'grab'
        s.hoverNode = over ? over.id : null
        s.hoverEdge = over ? null : pickEdge(mx, my)
      }
    }
    const leave = () => { s.hoverEdge = null; s.hoverNode = null }
    const pickEdge = (mx, my) => {
      let best = null, bd = 7
      for (const l of view.edges()) {
        const p = view.vis.get(l.source), q = view.vis.get(l.target)
        const ax = p.x * s.tf.k + s.tf.x, ay = p.y * s.tf.k + s.tf.y, bx = q.x * s.tf.k + s.tf.x, by = q.y * s.tf.k + s.tf.y
        const dx = bx - ax, dy = by - ay, len2 = dx * dx + dy * dy || 1
        const u = Math.max(0, Math.min(1, ((mx - ax) * dx + (my - ay) * dy) / len2))
        const d = Math.hypot(mx - (ax + u * dx), my - (ay + u * dy))
        if (d < bd) { best = l; bd = d }
      }
      return best
    }
    const up = () => {
      if (drag) { drag.fixed = false; if (!moved) choose(drag.id) }
      else if (pan && !moved) setSelected(null)
      drag = pan = null
    }
    const wheel = (e) => {
      e.preventDefault()
      const [mx, my] = pos(e)
      const k = Math.min(3, Math.max(0.2, s.tf.k * (e.deltaY < 0 ? 1.12 : 0.89)))
      s.tf = { k, x: mx - ((mx - s.tf.x) * k) / s.tf.k, y: my - ((my - s.tf.y) * k) / s.tf.k }
    }
    cv.addEventListener('pointerdown', down); cv.addEventListener('pointermove', move)
    cv.addEventListener('pointerup', up); cv.addEventListener('pointerleave', leave); cv.addEventListener('wheel', wheel, { passive: false })
    return () => {
      cancelAnimationFrame(raf); ro?.disconnect()
      cv.removeEventListener('pointerdown', down); cv.removeEventListener('pointermove', move)
      cv.removeEventListener('pointerup', up); cv.removeEventListener('pointerleave', leave); cv.removeEventListener('wheel', wheel)
    }
  }, [view, choose, t, setSelected])

  const hits = useMemo(() => (index ? search(index, query) : []), [index, query])
  const node = selected && index ? index.nodes.get(selected) : null
  const groups = useMemo(() => {
    if (!node) return []
    const g = new Map()
    for (const e of index.adj.get(node.id)) {
      if (index.nodes.get(e.to).type === 'ColorMapping') continue
      const key = `${e.out ? '' : '← '}${t(`ontology.rel.${e.rel}`, e.rel)}`
      if (!g.has(key)) g.set(key, [])
      g.get(key).push(e)
    }
    return [...g.entries()]
  }, [node, index, t])

  if (error) return <p role="alert" className="p-6 text-error">{t('ontology.loadError')}</p>
  if (!index) return <p className="p-6 text-on-surface-variant">{t('ontology.loading')}</p>

  const facts = node ? [
    node.color && t('ontology.fact.color', { value: node.color }),
    node.observability && t('ontology.fact.observability', { value: t(`ontology.obs.${node.observability}`, node.observability) }),
    node.generalDangerSign && t('ontology.fact.gds'),
    node.min_days !== undefined && node.type === 'AgeGroup' && t('ontology.fact.days', { from: node.min_days, to: node.max_days }),
  ].filter(Boolean) : []

  return (
    <div className="flex flex-col md:flex-row flex-1 min-h-0 w-full">
      <div className="relative flex-1 min-h-[55vh] md:min-h-0">
        <canvas ref={canvasRef} role="img" aria-label={t('ontology.canvasLabel')} className="absolute inset-0 w-full h-full cursor-grab" style={{ touchAction: 'none' }} />
        <div className="absolute left-3 top-3 right-3 flex flex-wrap gap-2 items-start">
          <div className="relative">
            <input
              value={query} onChange={(e) => setQuery(e.target.value)} type="search" autoComplete="off"
              placeholder={t('ontology.search')} aria-label={t('ontology.search')}
              className="w-64 max-w-[70vw] rounded-lg border border-outline bg-surface-container-lowest px-3 py-1.5 text-body-sm text-on-surface placeholder:text-on-surface-variant/70 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
            />
            {hits.length > 0 && (
              <ul className="absolute left-0 top-full mt-1 w-72 max-h-64 overflow-auto rounded-lg border border-outline-variant bg-surface-container-lowest shadow-soft z-10">
                {hits.map((n) => (
                  <li key={n.id}>
                    <button type="button" onClick={() => { setQuery(''); choose(n.id) }} className="w-full text-left px-3 py-1.5 text-body-sm hover:bg-surface-container-low flex gap-2 items-baseline">
                      <span className="w-2 h-2 rounded-full shrink-0" style={{ background: TYPE_COLOR[n.type] }} aria-hidden="true" />
                      <span className="text-on-surface">{labelOf(n, lang)}</span>
                      <span className="text-label-sm text-on-surface-variant">{t(`ontology.type.${n.type}`, n.type)}</span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
          <button type="button" onClick={restart} className="rounded-lg border border-outline-variant bg-surface-container-lowest px-3 py-1.5 text-body-sm text-on-surface hover:bg-surface-container-low focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary">{t('ontology.reset')}</button>
          <button type="button" onClick={fitNow} className="rounded-lg border border-outline-variant bg-surface-container-lowest px-3 py-1.5 text-body-sm text-on-surface hover:bg-surface-container-low focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary">{t('ontology.fit')}</button>
        </div>
        <div className="absolute left-3 bottom-3 right-3 flex flex-nowrap md:flex-wrap overflow-x-auto gap-x-3 gap-y-1 rounded-lg border border-outline-variant bg-surface-container-lowest px-3 py-1.5 text-label-sm text-on-surface-variant">
          {LEGEND_TYPES.map((type) => {
            const off = view?.hidden.has(type)
            return (
              <button key={type} type="button" aria-pressed={!off} onClick={() => { view.toggleType(type); bump((n) => n + 1) }} className={`inline-flex shrink-0 items-center gap-1.5 rounded focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary ${off ? 'opacity-40' : ''}`}>
                <span className="w-2.5 h-2.5 rounded-full" style={{ background: TYPE_COLOR[type] }} aria-hidden="true" />{t(`ontology.type.${type}`, type)}
              </button>
            )
          })}
        </div>
      </div>

      <aside className="md:w-80 lg:w-96 md:border-l border-t md:border-t-0 border-outline-variant bg-surface-container-lowest p-4 overflow-y-auto max-h-[45vh] md:max-h-none">
        {!node ? (
          <>
            <h2 className="text-headline-sm text-on-surface">{t('ontology.title')}</h2>
            <p className="mt-1 text-body-sm text-on-surface-variant">{t('ontology.subtitle')}</p>
            <p className="mt-4 text-body-sm text-on-surface-variant">{t('ontology.help')}</p>
          </>
        ) : (
          <>
            <div className="text-label-sm text-on-surface-variant">{t(`ontology.type.${node.type}`, node.type)}</div>
            <h2 className="text-headline-sm text-on-surface">{labelOf(node, lang)}</h2>
            <p className="text-body-sm text-on-surface-variant">{labelOf(node, lang === 'vi' ? 'en' : 'vi') !== labelOf(node, lang) ? labelOf(node, lang === 'vi' ? 'en' : 'vi') : ''}</p>
            <code className="text-label-sm text-on-surface-variant break-all">{node.id}</code>
            {facts.length > 0 && <p className="mt-2 text-body-sm text-on-surface-variant">{facts.join(', ')}</p>}
            {view && view.hiddenCount(node.id) > 0 && (
              <button type="button" onClick={() => choose(node.id)} className="mt-3 rounded-lg bg-primary text-on-primary px-4 py-2 text-label-md hover:bg-surface-tint focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary">
                {t('ontology.showMore', { count: view.hiddenCount(node.id) })}
              </button>
            )}
            {groups.map(([key, list]) => (
              <section key={key} className="mt-4">
                <h3 className="text-label-md text-on-surface-variant">{key} ({list.length})</h3>
                <ul>
                  {list.slice(0, 40).map((e, i) => {
                    const to = index.nodes.get(e.to)
                    return (
                      <li key={`${e.to}-${i}`}>
                        <button type="button" onClick={() => choose(e.to)} className="w-full text-left py-1 flex gap-2 items-baseline hover:underline text-body-sm text-on-surface focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary">
                          <span className="w-2 h-2 rounded-full shrink-0" style={{ background: TYPE_COLOR[to.type] }} aria-hidden="true" />
                          <span>{labelOf(to, lang)}{e.page ? <span className="text-on-surface-variant"> p.{e.page}</span> : null}{e.n ? <span className="text-on-surface-variant"> (≥{e.n})</span> : null}</span>
                        </button>
                      </li>
                    )
                  })}
                </ul>
                {list.length > 40 && <p className="text-label-sm text-on-surface-variant">{t('ontology.more', { count: list.length - 40 })}</p>}
              </section>
            ))}
          </>
        )}
      </aside>
    </div>
  )
}
