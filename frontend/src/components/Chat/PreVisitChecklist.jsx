import { useState } from 'react'
import { useTranslation } from 'react-i18next'

export default function PreVisitChecklist({ items }) {
  const { t, i18n } = useTranslation()
  const [checked, setChecked] = useState({})
  const [copied, setCopied] = useState(false)

  if (!items || items.length === 0) return null

  const toggle = (idx) =>
    setChecked(prev => ({ ...prev, [idx]: !prev[idx] }))

  const checkedCount = Object.values(checked).filter(Boolean).length

  const getFormattedChecklist = () => {
    const lines = items.map((item, idx) => `${checked[idx] ? '[x]' : '[ ]'} ${item}`)
    return `${t('checklist.docTitle')}\n${t('checklist.docDate')}: ${new Date().toLocaleDateString(i18n.language)}\n---------------------------------\n${lines.join('\n')}`
  }

  const handleCopy = () => {
    const text = getFormattedChecklist()
    navigator.clipboard.writeText(text).then(() => {
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    })
  }

  const handleDownload = () => {
    const text = getFormattedChecklist()
    const blob = new Blob([text], { type: 'text/plain;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `${t('checklist.fileName')}_${new Date().toISOString().slice(0, 10)}.txt`
    document.body.appendChild(link)
    link.click()
    document.body.removeChild(link)
    URL.revokeObjectURL(url)
  }

  const btn = 'inline-flex h-8 items-center gap-1.5 rounded-full border border-outline-variant bg-surface px-3 text-label-sm text-on-surface transition-colors hover:border-outline hover:bg-surface-container-low focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary'

  return (
    <section>
      <div className="flex flex-wrap items-center gap-2">
        <h4 className="text-[15.5px] font-semibold leading-snug text-on-surface">{t('checklist.title')}</h4>
        <span className="mr-auto rounded-full bg-surface-container px-2.5 py-1 text-label-sm font-normal tabular text-on-surface-variant">
          {t('checklist.ready', { checked: checkedCount, total: items.length })}
        </span>
        <button type="button" onClick={handleCopy} title={t('checklist.copyTitle')} className={btn}>
          <span className="material-symbols-outlined text-[16px]" aria-hidden="true">{copied ? 'check' : 'content_copy'}</span>
          <span className="max-sm:sr-only">{copied ? t('checklist.copied') : t('checklist.copy')}</span>
        </button>
        <button type="button" onClick={handleDownload} title={t('checklist.downloadTitle')} className={btn}>
          <span className="material-symbols-outlined text-[16px]" aria-hidden="true">download</span>
          <span className="max-sm:sr-only">{t('checklist.export')}</span>
        </button>
      </div>
      <ul className="mt-2 flex flex-col">
        {items.map((item, idx) => (
          <li key={idx}>
            <label className="group flex cursor-pointer items-start gap-3 rounded-xl py-1.5">
              <input type="checkbox" className="peer sr-only" checked={!!checked[idx]} onChange={() => toggle(idx)} />
              <span
                aria-hidden="true"
                className="mt-px flex size-[22px] shrink-0 items-center justify-center rounded-full border-[1.5px] border-outline text-transparent transition-colors group-hover:border-primary peer-checked:border-primary peer-checked:bg-primary peer-checked:text-on-primary peer-focus-visible:outline peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-primary"
              >
                <span className="material-symbols-outlined text-[15px]">check</span>
              </span>
              <span className="min-w-0 pt-px text-body-sm text-on-surface transition-colors peer-checked:text-on-surface-variant">{item}</span>
            </label>
          </li>
        ))}
      </ul>
    </section>
  )
}
