// The backend refuses a chat message with 429 and { detail: { code: 'usage_limit', scope, retry_after, resets_at } }
// (backend/api/middleware/usage_guard.py). These helpers turn that into what UsageLimitNotice shows.

const SCOPES = ['busy', 'minute', 'session', 'user_day', 'global_day']

/** The limit behind a failed request, or null when it failed for another reason. */
export function usageLimitOf(error) {
  const detail = error?.response?.data?.detail
  if (error?.response?.status !== 429 || detail?.code !== 'usage_limit') return null
  return {
    scope: SCOPES.includes(detail.scope) ? detail.scope : 'other',
    seconds: detail.retry_after ?? null,
    resetsAt: detail.resets_at ?? null,
  }
}

/** When the limit resets, in the parent's own time zone: "07:00", or with the date when that is not today. */
export function formatReset(resetsAt, lang, now = new Date()) {
  const at = new Date(resetsAt)
  if (!resetsAt || Number.isNaN(at.getTime())) return null
  const sameDay = at.toDateString() === now.toDateString()
  return at.toLocaleString(lang === 'vi' ? 'vi-VN' : 'en-US', {
    hour: '2-digit',
    minute: '2-digit',
    ...(!sameDay && { day: 'numeric', month: lang === 'vi' ? 'numeric' : 'short' }),
  })
}
