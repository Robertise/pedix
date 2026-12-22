const LEVEL_COLOR = {
  self_care: 'var(--color-self-care)',
  routine: 'var(--color-routine)',
  soon: 'var(--color-soon)',
  urgent: 'var(--color-urgent)',
  emergency: 'var(--color-emergency)',
}

/**
 * The Pedix logo inside a thin ring that shows what the assistant is doing: the ring turns while the agents work and
 * takes the colour of the care level once that level is settled. Decorative: the same facts are always in words beside it.
 */
export default function StatusRing({ working = false, level = null, size = 36, className = '' }) {
  return (
    <span
      aria-hidden="true"
      className={`status-ring ${working ? 'is-working' : ''} ${className}`}
      style={{ width: size, height: size, ...(LEVEL_COLOR[level] && { '--ring': LEVEL_COLOR[level] }) }}
    >
      <img src="/logo_light.png" alt="" className="w-[62%] object-contain dark:hidden" />
      <img src="/logo_dark.png" alt="" className="hidden w-[62%] object-contain dark:block" />
    </span>
  )
}
