/** "2024-06-01" or a timestamp as "1 tháng 6, 2024" / "June 1, 2024". Plain dates stay on their own day in every time zone. */
export function formatDate(value, lang) {
  const date = new Date(value)
  if (!value || Number.isNaN(date.getTime())) return value || ''
  return new Intl.DateTimeFormat(lang, {
    day: 'numeric', month: 'long', year: 'numeric', timeZone: /^\d{4}-\d{2}-\d{2}$/.test(value) ? 'UTC' : undefined,
  }).format(date)
}
