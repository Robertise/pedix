// The Communicator opens its answer with one bold sentence ("**Your baby should see a doctor within 24 hours.** ...").
// The cards show that sentence as their title. Anything that is not clearly one whole bold sentence stays in the text,
// so no words are ever lost or cut in half.
const BOLD_START = /^\s*(?:⚠️?\s*)?\*\*([^*\n]{4,180})\*\*/u

/** { headline, body }: the opening bold sentence without its full stop, and the rest of the markdown. */
export function splitHeadline(markdown) {
  const text = markdown || ''
  const match = BOLD_START.exec(text)
  if (!match) return { headline: null, body: text }
  const inner = match[1].trim()
  let rest = text.slice(match[0].length)
  const endsInside = /[.!?]$/.test(inner)
  const endsAfter = /^\s*(?:[.!?](?=\s|$)|\n|$)/.test(rest)
  if (!endsInside && !endsAfter) return { headline: null, body: text }
  if (!endsInside) rest = rest.replace(/^\s*[.!?](?=\s|$)/, '')
  return { headline: inner.replace(/\.$/, ''), body: rest.trim() }
}
