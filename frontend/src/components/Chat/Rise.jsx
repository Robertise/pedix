import { useState } from 'react'
import { motion, useReducedMotion } from 'framer-motion'
import { SMOOTH_EASE } from '../Welcome/motionTokens'

const FRESH_MS = 1500

/**
 * Lets its children rise into place and fade in, once, when they are new.
 * `at` is when the content arrived. Older content (reopening the panel, going back to an earlier message) is simply there.
 */
export default function Rise({ as = 'div', at, delay = 0, children, ...rest }) {
  const reduceMotion = useReducedMotion()
  const [fresh] = useState(() => at != null && Date.now() - at < FRESH_MS)
  const Tag = motion[as]
  return (
    <Tag
      initial={fresh && !reduceMotion ? { opacity: 0, y: 16 } : false}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.55, ease: SMOOTH_EASE, delay: delay / 1000 }}
      {...rest}
    >
      {children}
    </Tag>
  )
}
