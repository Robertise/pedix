import { motion } from 'framer-motion'

const NODES = [
  { id: 'n1', cx: 120, cy: 110, r: 3.5, dur: 11, delay: 0 },
  { id: 'n2', cx: 290, cy: 195, r: 2.5, dur: 14, delay: 1.2 },
  { id: 'n3', cx: 470, cy: 85, r: 3, dur: 12, delay: 0.6 },
  { id: 'n4', cx: 760, cy: 140, r: 2.8, dur: 15, delay: 2 },
  { id: 'n5', cx: 990, cy: 95, r: 3.5, dur: 13, delay: 0.8 },
  { id: 'n6', cx: 1180, cy: 210, r: 2.5, dur: 10.5, delay: 1.5 },
  { id: 'n7', cx: 1320, cy: 120, r: 3, dur: 12.5, delay: 0.3 },
  { id: 'n8', cx: 195, cy: 365, r: 2.5, dur: 13.5, delay: 1.8 },
  { id: 'n9', cx: 430, cy: 420, r: 3.2, dur: 11.5, delay: 0.4 },
  { id: 'n10', cx: 680, cy: 380, r: 2.5, dur: 14.5, delay: 2.2 },
  { id: 'n11', cx: 960, cy: 400, r: 3, dur: 12, delay: 1.1 },
  { id: 'n12', cx: 1230, cy: 360, r: 3.2, dur: 13, delay: 0.9 },
]

const EDGES = [
  ['n1', 'n2'], ['n2', 'n3'], ['n3', 'n4'], ['n4', 'n5'], ['n5', 'n6'], ['n6', 'n7'],
  ['n1', 'n8'], ['n2', 'n9'], ['n8', 'n9'], ['n9', 'n10'], ['n4', 'n10'], ['n10', 'n11'],
  ['n5', 'n11'], ['n11', 'n12'], ['n6', 'n12'],
]

const nodeById = Object.fromEntries(NODES.map((n) => [n.id, n]))

/** Ambient animated backdrop for the dark ontology spotlight section. */
export default function OntologyAmbientBg() {
  return (
    <div aria-hidden="true" className="pointer-events-none absolute inset-0 overflow-hidden">
      {/* Subtle drifting radial aurora glows */}
      <motion.div
        animate={{ x: [0, 48, -24, 0], y: [0, -28, 20, 0], scale: [1, 1.12, 0.96, 1] }}
        transition={{ duration: 18, repeat: Infinity, ease: 'easeInOut' }}
        className="absolute -left-24 -top-28 size-[34rem] rounded-full bg-blue-600/20 blur-[110px]"
      />
      <motion.div
        animate={{ x: [0, -40, 26, 0], y: [0, 32, -18, 0], scale: [1, 0.94, 1.14, 1] }}
        transition={{ duration: 22, repeat: Infinity, ease: 'easeInOut' }}
        className="absolute -bottom-32 -right-24 size-[32rem] rounded-full bg-sky-400/15 blur-[110px]"
      />
      <motion.div
        animate={{ opacity: [0.08, 0.16, 0.08], scale: [0.95, 1.08, 0.95] }}
        transition={{ duration: 14, repeat: Infinity, ease: 'easeInOut' }}
        className="absolute left-1/2 top-1/2 size-[26rem] -translate-x-1/2 -translate-y-1/2 rounded-full bg-cyan-400/20 blur-[100px]"
      />

      {/* Fine dot matrix texture */}
      <div
        className="absolute inset-0 opacity-[0.12]"
        style={{ backgroundImage: 'radial-gradient(rgba(148,197,255,0.7) 1px, transparent 1px)', backgroundSize: '30px 30px' }}
      />

      {/* Gently pulsing constellation echoing PedOnto's knowledge graph */}
      <svg
        viewBox="0 0 1440 520"
        preserveAspectRatio="xMidYMid slice"
        className="absolute inset-0 size-full opacity-55"
      >
        {EDGES.map(([fromId, toId], i) => {
          const a = nodeById[fromId]
          const b = nodeById[toId]
          return (
            <motion.line
              key={`${fromId}-${toId}`}
              x1={a.cx}
              y1={a.cy}
              x2={b.cx}
              y2={b.cy}
              stroke="rgba(125,180,255,0.28)"
              strokeWidth="1"
              animate={{ opacity: [0.18, 0.52, 0.18] }}
              transition={{ duration: 5 + (i % 4), repeat: Infinity, delay: (i % 5) * 0.6, ease: 'easeInOut' }}
            />
          )
        })}
        {NODES.map((n) => (
          <motion.circle
            key={n.id}
            cx={n.cx}
            cy={n.cy}
            r={n.r}
            fill="rgba(165,212,255,0.88)"
            style={{ transformOrigin: `${n.cx}px ${n.cy}px` }}
            animate={{
              scale: [0.85, 1.5, 0.85],
              opacity: [0.3, 0.95, 0.3],
            }}
            transition={{
              duration: n.dur * 0.55,
              repeat: Infinity,
              delay: n.delay,
              ease: 'easeInOut',
            }}
          />
        ))}
      </svg>
    </div>
  )
}
