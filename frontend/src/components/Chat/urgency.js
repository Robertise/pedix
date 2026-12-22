export const URGENCY_LEVELS = ['self_care', 'routine', 'soon', 'urgent', 'emergency']

// Colour and icon always travel together, so the level never depends on colour alone.
export const URGENCY_STYLE = {
  self_care: { icon: 'home', tone: 'bg-self-care-container text-self-care', dot: 'bg-self-care', wash: 'var(--color-self-care-container)' },
  routine:   { icon: 'event_available', tone: 'bg-routine-container text-routine', dot: 'bg-routine', wash: 'var(--color-routine-container)' },
  soon:      { icon: 'schedule', tone: 'bg-soon-container text-soon', dot: 'bg-soon', wash: 'var(--color-soon-container)' },
  urgent:    { icon: 'priority_high', tone: 'bg-urgent-container text-urgent', dot: 'bg-urgent', wash: 'var(--color-urgent-container)' },
  emergency: { icon: 'emergency', tone: 'bg-emergency-container text-emergency', dot: 'bg-emergency', wash: 'var(--color-emergency-container)' },
}
