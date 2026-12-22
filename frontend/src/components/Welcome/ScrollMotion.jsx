import { motion, useScroll, useSpring } from 'framer-motion'
import { REVEAL_VIEWPORT, SMOOTH_EASE } from './motionTokens'

/**
 * Scroll-triggered entrance for welcome sections.
 * Waits until the block is genuinely inside the viewport before gliding in smoothly.
 */
export function Reveal({
  children,
  className = '',
  delay = 0,
  y = 36,
  x = 0,
  scale = 1,
  duration = 0.95,
}) {
  return (
    <motion.div
      className={className}
      initial={{ opacity: 0, y, x, scale }}
      whileInView={{ opacity: 1, y: 0, x: 0, scale: 1 }}
      viewport={REVEAL_VIEWPORT}
      transition={{ duration, delay, ease: SMOOTH_EASE }}
    >
      {children}
    </motion.div>
  )
}

/** Smooth scroll progress bar pinned to the bottom edge of the sticky navbar. */
export function ScrollProgressBar({ containerRef }) {
  const { scrollYProgress } = useScroll({ container: containerRef })
  const scaleX = useSpring(scrollYProgress, {
    stiffness: 110,
    damping: 28,
    restDelta: 0.001,
  })

  return (
    <motion.div
      aria-hidden="true"
      style={{ scaleX }}
      className="pointer-events-none absolute inset-x-0 bottom-0 h-[2px] origin-left bg-[linear-gradient(90deg,var(--color-primary),#3b82f6,var(--color-tertiary))]"
    />
  )
}
