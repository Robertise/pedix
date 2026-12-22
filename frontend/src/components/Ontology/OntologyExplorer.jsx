/* The force layout is mutable simulation state that handlers and the animation
   loop change on purpose; React only re-renders the side panel (through `bump`). */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useThemeStore } from '../../store/themeStore'
import { LEGEND_TYPES, TYPE_COLOR, View, buildIndex, fitTransform, focusTransform, radiusOf } from './graphModel'
import NodeSearch from './NodeSearch'
import { GraphIntro, NodeDetails } from './NodePanel'
import { LEVELS_GRADIENT, cssColorOf, useNodeName } from './nodeName'

/** Canvas cannot read CSS classes, so the few neutral colours it needs are read from the design tokens. */
function readPalette() {
  const css = getComputedStyle(document.documentElement)
  const get = (name, fallback) => css.getPropertyValue(name).trim() || fallback
  return {
    ink: get('--color-on-surface', '#1d2330'),
    edge: get('--color-outline-soft', '#c9cfdb'),
    muted: get('--color-on-surface-variant', '#6b7385'),
    ring: get('--color-primary', '#2f66c8'),
    halo: get('--color-background', '#ffffff'),
    self_care: get('--color-self-care', TYPE_COLOR.UrgencyLevel),
    routine: get('--color-routine', TYPE_COLOR.UrgencyLevel),
    soon: get('--color-soon', TYPE_COLOR.UrgencyLevel),
    urgent: get('--color-urgent', TYPE_COLOR.UrgencyLevel),
    emergency: get('--color-emergency', TYPE_COLOR.UrgencyLevel),
  }
}

const BORN_MS = 420                    // a new node grows to its size
const PULSE_MS = 900                   // a dot runs along the links of the node that was just opened
const MAX_NAMED_LINKS = 24             // more relation names than this would cover each other
const calmMotion = () => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false
const easeOut = (x) => 1 - (1 - Math.min(1, Math.max(0, x))) ** 3

const TOOL = 'inline-flex h-[42px] shrink-0 items-center justify-center gap-2 rounded-full border px-3 text-label-md shadow-soft transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary lg:px-4'
const TOOL_OFF = 'border-outline-variant bg-surface text-on-surface hover:border-outline hover:bg-surface-container-low'
const TOOL_ON = 'border-transparent bg-primary-container text-on-primary-container'

const DATA_URL = `${import.meta.env.BASE_URL}ontology/pedonto.graph.json`

const ZoomButton = ({ label, icon, onClick }) => (
  <button type="button" onClick={onClick} aria-label={label} title={label} className={`${TOOL} ${TOOL_OFF} !size-[38px] !px-0`}>
    <span className="material-symbols-outlined text-[20px]" aria-hidden="true">{icon}</span>
  </button>
)

/**
 * Touchable knowledge graph of PedOnto. Click a node to reveal what is connected to it (14 at a time); the view follows
 * it to the middle. The side panel lists every connection of the selected node, and each entry is a button.
 * `focus` is an optional node id to select on load (for links such as /ontology?focus=PO:fd_fever).
 */
export default function OntologyExplorer({ focus }) {
  const { t, i18n } = useTranslation()
  const { theme } = useThemeStore()
  const nameOf = useNodeName()
  const [index, setIndex] = useState(null)
  const [error, setError] = useState(false)
  const [picked, setPicked] = useState(undefined)     // undefined: nothing clicked yet, show the `focus` node if any
  const [relNames, setRelNames] = useState(false)
  const [, bump] = useState(0)                      // re-render after the view object changes
  const canvasRef = useRef(null)
  const panelRef = useRef(null)
  const legendRef = useRef(null)
  // The view is created once per data load; its mutable layout state is changed by handlers and the animation loop.
  const view = useMemo(() => {
    if (!index) return null
    const v = new View(index)
    if (focus && index.nodes.has(focus)) { v.add(focus); v.expand(focus) }
    return v
  }, [index, focus])
  const selected = picked === undefined ? (focus && index?.nodes.has(focus) ? focus : null) : picked
  // `aim` is what the camera glides to: a node id, 'all', or null once the user has moved it themselves.
  const stateRef = useRef({ tf: { k: 0.9, x: 0, y: 0 }, size: { W: 800, H: 600 }, aim: 'all', born: new Map(), pulseAt: 0 })
  const liveRef = useRef({})
  useEffect(() => {
    liveRef.current = { selected, theme, relNames, nameOf, relOf: (l) => t(`ontology.rel.${l.rel}`, { count: l.n, defaultValue: l.rel }) }
    stateRef.current.dirty = true
  })
  useEffect(() => { if (panelRef.current) panelRef.current.scrollTop = 0 }, [selected])

  useEffect(() => {
    let alive = true
    fetch(DATA_URL).then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
      .then((data) => { if (alive) setIndex(buildIndex(data)) })
      .catch(() => { if (alive) setError(true) })
    return () => { alive = false }
  }, [])

  const choose = useCallback((id) => {
    const s = stateRef.current
    if (!view || !view.index.nodes.has(id)) return
    if (!view.vis.has(id)) {
      const from = liveRef.current.selected
      view.add(id, from && view.vis.has(from) ? from : undefined)
    }
    view.expand(id)
    s.aim = id
    s.pulseAt = performance.now()
    setPicked(id)
    bump((n) => n + 1)
  }, [view])

  const restart = () => {
    view.reset()
    Object.assign(stateRef.current, { aim: 'all', born: new Map() })
    setPicked(null)
    bump((n) => n + 1)
  }
  const fitAll = () => { Object.assign(stateRef.current, { aim: 'all', dirty: true }) }
  const zoomBy = (factor) => {
    const s = stateRef.current, { W, H } = s.size
    const k = Math.min(3, Math.max(0.2, s.tf.k * factor))
    s.aim = null
    s.goal = { k, x: W / 2 - ((W / 2 - s.tf.x) * k) / s.tf.k, y: H / 2 - ((H / 2 - s.tf.y) * k) / s.tf.k }
  }

  // start the simulation once the data is here
  useEffect(() => {
    if (!view) return undefined
    const s = stateRef.current
    s.aim = liveRef.current.selected || 'all'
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
      s.dirty = true
      if (s.first !== true) { s.first = true; s.tf = { k: 0.6, x: s.size.W / 2, y: s.size.H / 2 } }
    }
    resize()
    const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(resize) : null
    ro?.observe(cv)
    document.fonts?.ready.then(() => { s.dirty = true })

    const colorOf = (n) => (n.type === 'UrgencyLevel' ? s.palette[n.value] : TYPE_COLOR[n.type]) || '#888'
    /** Text with a rim in the background colour, so a link behind it never crosses the letters. */
    const write = (text, x, y, color, font) => {
      ctx.font = font; ctx.textAlign = 'center'; ctx.lineJoin = 'round'
      ctx.strokeStyle = s.palette.halo; ctx.lineWidth = 4; ctx.strokeText(text, x, y)
      ctx.fillStyle = color; ctx.fillText(text, x, y)
    }

    const draw = (now) => {
      const { tf, size: { W, H } } = s
      const { selected: sel, theme: th, relNames: named, nameOf: nameOfNode, relOf } = liveRef.current
      if (s.paletteTheme !== th) { s.palette = readPalette(); s.paletteTheme = th }
      const { ink, edge, muted, ring, halo } = s.palette
      ctx.setTransform(s.dpr || 1, 0, 0, s.dpr || 1, 0, 0)
      ctx.clearRect(0, 0, W, H)
      cv.style.backgroundPosition = `${tf.x}px ${tf.y}px`
      const sx = (x) => x * tf.k + tf.x, sy = (y) => y * tf.k + tf.y
      const near = new Set()
      if (sel) for (const e of view.index.adj.get(sel)) near.add(e.to)

      const edges = view.edges()
      const hotEdges = []
      for (const l of edges) {
        const p = view.vis.get(l.source), q = view.vis.get(l.target)
        const hot = sel && (l.source === sel || l.target === sel)
        if (hot) hotEdges.push(l)
        ctx.globalAlpha = sel && !hot && s.hoverEdge !== l ? 0.45 : 1
        ctx.strokeStyle = hot || s.hoverEdge === l ? ring : edge
        ctx.lineWidth = hot || s.hoverEdge === l ? 1.6 : 1
        ctx.beginPath(); ctx.moveTo(sx(p.x), sy(p.y)); ctx.lineTo(sx(q.x), sy(q.y)); ctx.stroke()
      }
      ctx.globalAlpha = 1

      const pulse = calm ? 1 : (now - s.pulseAt) / PULSE_MS
      if (sel && pulse < 1) {
        const u = easeOut(pulse), c = view.vis.get(sel)
        ctx.fillStyle = ring; ctx.globalAlpha = 1 - pulse
        for (const l of hotEdges) {
          const o = view.vis.get(l.source === sel ? l.target : l.source)
          ctx.beginPath(); ctx.arc(sx(c.x + (o.x - c.x) * u), sy(c.y + (o.y - c.y) * u), 3, 0, 7); ctx.fill()
        }
        ctx.globalAlpha = 1
      }

      let growing = false
      const names = []
      for (const v of view.vis.values()) {
        const n = view.index.nodes.get(v.id)
        if (!view.shown(v.id)) continue
        if (!s.born.has(v.id)) s.born.set(v.id, now)
        const grown = calm ? 1 : easeOut((now - s.born.get(v.id)) / BORN_MS)
        if (grown < 1) growing = true
        const isSel = v.id === sel, big = radiusOf(n.type) >= 12
        const r = (radiusOf(n.type) * Math.sqrt(tf.k) + (isSel ? 5 : 1)) * grown, x = sx(v.x), y = sy(v.y)
        const color = colorOf(n)
        ctx.globalAlpha = sel && !isSel && !near.has(v.id) && v.id !== s.hoverNode ? 0.35 : 1
        // the rim separates a node from the links under it
        ctx.fillStyle = halo; ctx.beginPath(); ctx.arc(x, y, r + 2, 0, 7); ctx.fill()
        ctx.fillStyle = color; ctx.beginPath(); ctx.arc(x, y, r, 0, 7); ctx.fill()
        if (isSel) {
          ctx.lineWidth = 3; ctx.strokeStyle = ring; ctx.beginPath(); ctx.arc(x, y, r + 4, 0, 7); ctx.stroke()
        } else if (view.hiddenCount(v.id) > 0) {
          ctx.lineWidth = 1.5; ctx.strokeStyle = color; ctx.beginPath(); ctx.arc(x, y, r + 3.5, 0, 7); ctx.stroke()
        }
        if (isSel || v.id === s.hoverNode || (near.has(v.id) && near.size <= 20 && tf.k > 0.5) || (view.vis.size <= 12 && tf.k > 0.55) || big) {
          const text = nameOfNode(n), max = isSel || v.id === s.hoverNode ? 48 : 26
          names.push({
            text: text.length > max ? `${text.slice(0, max - 1).trimEnd()}…` : text,
            x, y: y + r + 17, strong: isSel || big, alpha: ctx.globalAlpha,
            rank: isSel || v.id === s.hoverNode ? 0 : near.has(v.id) ? 1 : 2,
          })
        }
      }
      // A name that would cover one already written is left out; hovering its node, or zooming in, shows it.
      const written = []
      const isFree = (x, y, half) => !written.some((w) => Math.abs(w.x - x) < w.half + half && Math.abs(w.y - y) < 15)
      for (const { text, x, y, strong, alpha } of names.sort((a, b) => a.rank - b.rank)) {
        const label = text.charAt(0).toUpperCase() + text.slice(1), font = `${strong ? '600 13.5px' : '500 12.5px'} Commissioner, system-ui`
        ctx.font = font
        const half = ctx.measureText(label).width / 2 + 3
        if (!isFree(x, y, half)) continue
        written.push({ x, y, half })
        ctx.globalAlpha = alpha
        write(label, x, y, ink, font)
      }
      ctx.globalAlpha = 1

      // Relation names: always for the link under the pointer; for the rest only on request, and while they are few.
      const listed = sel ? hotEdges : edges
      const labelled = new Set(named && listed.length <= MAX_NAMED_LINKS ? listed : [])
      if (s.hoverEdge && edges.includes(s.hoverEdge)) labelled.add(s.hoverEdge)
      for (const l of labelled) {
        const p = view.vis.get(l.source), q = view.vis.get(l.target)
        const text = relOf(l), x = (sx(p.x) + sx(q.x)) / 2, y = (sy(p.y) + sy(q.y)) / 2 + 4, font = '400 12px Commissioner, system-ui'
        ctx.font = font
        const half = ctx.measureText(text).width / 2 + 3
        if (l !== s.hoverEdge && !isFree(x, y, half)) continue
        written.push({ x, y, half })
        write(text, x, y, l === s.hoverEdge ? ink : muted, font)
      }
      return growing || pulse < 1
    }

    // The camera glides to what is aimed at while the layout is still settling. Frames are drawn only when something moves.
    const calm = calmMotion()
    const loop = (now) => {
      const moving = view.tick()
      if (s.aim) {
        const { W, H } = s.size, room = { bottom: (legendRef.current?.offsetHeight ?? 60) + 36 }   // names hang below their node
        s.goal = s.aim === 'all' ? fitTransform(view, W, H, room) : focusTransform(view, s.aim, W, H, room)
      }
      if (s.goal) {
        const { tf, goal } = s, u = calm ? 1 : 0.14
        s.tf = { k: tf.k + (goal.k - tf.k) * u, x: tf.x + (goal.x - tf.x) * u, y: tf.y + (goal.y - tf.y) * u }
        const arrived = Math.abs(goal.x - s.tf.x) + Math.abs(goal.y - s.tf.y) < 0.5 && Math.abs(goal.k - s.tf.k) < 0.002
        if (arrived && !moving) { s.tf = goal; s.goal = null; s.aim = null }
        s.dirty = true
      }
      if (moving || s.dirty) { s.dirty = false; s.dirty = draw(now) }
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
      if (drag) { moved = true; s.aim = s.goal = null; drag.x = (mx - s.tf.x) / s.tf.k; drag.y = (my - s.tf.y) / s.tf.k; view.heat = Math.max(view.heat, 0.3) }
      else if (pan) { moved = true; s.aim = s.goal = null; s.tf = { ...s.tf, x: pan.vx + mx - pan.x, y: pan.vy + my - pan.y } }
      else {
        const over = pick(mx, my)
        cv.style.cursor = over ? 'pointer' : 'grab'
        s.hoverNode = over ? over.id : null
        s.hoverEdge = over ? null : pickEdge(mx, my)
      }
      s.dirty = true
    }
    const leave = () => { s.hoverEdge = null; s.hoverNode = null; s.dirty = true }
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
      else if (pan && !moved) setPicked(null)
      drag = pan = null
    }
    const wheel = (e) => {
      e.preventDefault()
      const [mx, my] = pos(e)
      s.aim = s.goal = null
      s.dirty = true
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
  }, [view, choose])

  const counts = useMemo(() => {
    const byType = {}
    for (const n of index?.nodes.values() ?? []) byType[n.type] = (byType[n.type] || 0) + 1
    return byType
  }, [index])

  if (error) return <p role="alert" className="p-6 text-error">{t('ontology.loadError')}</p>
  if (!index) return <p className="p-6 text-on-surface-variant">{t('ontology.loading')}</p>

  const node = selected ? index.nodes.get(selected) : null
  return (
    <div className="flex min-h-0 w-full flex-1 flex-col md:flex-row">
      <div className="relative min-h-0 flex-[1_1_54%] md:flex-1">
        <canvas
          ref={canvasRef}
          role="img"
          aria-label={t('ontology.canvasLabel')}
          className="graph-paper absolute inset-0 h-full w-full cursor-grab"
          style={{ touchAction: 'none' }}
        />

        <div className="absolute left-3 right-3 top-3 flex items-start gap-2 md:left-4 md:right-4 md:top-4">
          <NodeSearch index={index} onChoose={choose} />
          <button type="button" onClick={() => setRelNames(!relNames)} aria-pressed={relNames} aria-label={t('ontology.toolbar.names')} title={t('ontology.toolbar.names')} className={`${TOOL} ${relNames ? TOOL_ON : TOOL_OFF}`}>
            <span className="material-symbols-outlined text-[20px]" aria-hidden="true">label</span>
            <span className="hidden lg:inline">{t('ontology.toolbar.names')}</span>
          </button>
          <button type="button" onClick={restart} aria-label={t('ontology.toolbar.reset')} title={t('ontology.toolbar.reset')} className={`${TOOL} ${TOOL_OFF}`}>
            <span className="material-symbols-outlined text-[20px]" aria-hidden="true">refresh</span>
            <span className="hidden lg:inline">{t('ontology.toolbar.reset')}</span>
          </button>
        </div>

        <div className="pointer-events-none absolute inset-x-0 bottom-0 flex flex-col items-end">
          <div className="pointer-events-auto mb-2.5 mr-3 flex flex-col gap-2 md:mr-4">
            <ZoomButton label={t('ontology.toolbar.zoomIn')} icon="add" onClick={() => zoomBy(1.35)} />
            <ZoomButton label={t('ontology.toolbar.zoomOut')} icon="remove" onClick={() => zoomBy(0.74)} />
            <ZoomButton label={t('ontology.toolbar.fit')} icon="fit_screen" onClick={fitAll} />
          </div>

          <div ref={legendRef} className="pointer-events-auto flex w-full gap-1.5 overflow-x-auto px-3 pb-3 [scrollbar-width:none] lg:flex-wrap lg:px-4 lg:pb-4">
            {LEGEND_TYPES.map((type) => {
              const off = view.hidden.has(type)
              return (
                <button
                  key={type}
                  type="button"
                  aria-pressed={!off}
                  onClick={() => { view.toggleType(type); bump((n) => n + 1) }}
                  className={`inline-flex h-[30px] shrink-0 items-center gap-1.5 rounded-full border border-outline-variant bg-surface px-3 text-label-sm font-normal transition-colors hover:border-outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary ${off ? 'text-on-surface-variant line-through' : 'text-on-surface'}`}
                >
                  <span
                    className={`h-2.5 rounded-full ${type === 'UrgencyLevel' ? 'w-5' : 'w-2.5'} ${off ? 'opacity-30' : ''}`}
                    style={{ background: type === 'UrgencyLevel' ? LEVELS_GRADIENT : cssColorOf({ type }) }}
                    aria-hidden="true"
                  />
                  {t(`ontology.type.${type}`, type)}
                  <span className="tabular text-on-surface-variant">{counts[type]}</span>
                </button>
              )
            })}
          </div>
        </div>
      </div>

      <aside
        ref={panelRef}
        lang={i18n.language}
        className="scroll-thin min-h-0 flex-[1_1_46%] overflow-y-auto border-t border-outline-variant bg-surface md:w-[360px] md:flex-none md:border-l md:border-t-0 lg:w-[404px]"
      >
        {node
          ? <NodeDetails key={node.id} index={index} node={node} hiddenCount={view.hiddenCount(node.id)} onChoose={choose} onClose={() => setPicked(null)} />
          : <GraphIntro index={index} onChoose={choose} />}
      </aside>
    </div>
  )
}
